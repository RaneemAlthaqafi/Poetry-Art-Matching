"""Poem -> painting matching, local and quota-free by default.

Offline, a VLM reads every painting once and writes three views of it, each embedded:
  0. reading  what it shows (scene, mood, emotions, themes, symbols, colours)
  1. verses   four lines of Arabic verse written while looking at it
  2. motifs   the Arabic poetic motifs and the kinds of poem it suits
Live, the poem is embedded once on the CPU (~0.1-0.3 s) and scored against the three views
(document expansion: the poem meets Arabic poetry about the painting, not an English caption).

Optional, off by default because free LLM quotas run out under load: an LLM reading of the poem and
a VLM rerank of the top candidates. Both fail fast and fall back to the local result.
"""
from __future__ import annotations

import json
import logging
import re
import threading

from concurrent.futures import ThreadPoolExecutor

import numpy as np

from ..config import get_settings
from ..llm import chat_json
from . import embedder
from .prompts import RERANK_SYSTEM, reading_to_text
from .readings import poem_reading

_READER = ThreadPoolExecutor(4, thread_name_prefix="poem-reading")

log = logging.getLogger(__name__)


def _tags(r: dict | None, *keys) -> set[str]:
    out = set()
    for k in keys:
        for t in (r or {}).get(k) or []:
            out.add(re.sub(r"^ال", "", str(t).strip()))
    return out


class PaintingIndex:
    def __init__(self):
        s = get_settings()
        meta_path, vec_path = s.index_dir / "paintings.json", s.index_dir / "embeddings.npy"
        if not meta_path.exists() or not vec_path.exists():
            raise FileNotFoundError("painting index missing: run `python -m scripts.build_index` first")
        self.paintings: list[dict] = json.loads(meta_path.read_text("utf-8"))
        self.vectors: np.ndarray = np.load(vec_path)
        self.by_id = {p["id"]: i for i, p in enumerate(self.paintings)}
        self.hidden = np.array([(p.get("reading") or {}).get("family_friendly") is False
                                for p in self.paintings], dtype=bool)
        fame = np.array([p.get("fame") or 0 for p in self.paintings], dtype=np.float32)
        self.fame_bonus = (0.04 * np.log1p(fame) / np.log1p(max(fame.max(), 1))).astype(np.float32)
        self.vlm_readings = sum(1 for p in self.paintings if (p.get("reading") or {}).get("source") != "metadata")
        log.info("painting index: %d paintings (%d with VLM readings)", len(self.paintings), self.vlm_readings)

    def __len__(self):
        return len(self.paintings)


class Matcher:
    def __init__(self):
        self.s = get_settings()
        self.index = PaintingIndex()

    # -- step 1 ---------------------------------------------------------------------------------
    def read_poem(self, text: str) -> dict | None:
        if not (self.s.llm_enabled and self.s.use_poem_reading):
            return None
        # the user never waits long: past the timeout the call keeps running in the background and
        # caches its reading on disk, so the next visitor to this poem gets the better match
        fut = _READER.submit(poem_reading, text, True)
        try:
            return fut.result(timeout=self.s.poem_reading_timeout)
        except Exception as e:  # noqa: BLE001 - timeout or any LLM failure falls back to the raw poem
            log.warning("poem reading unavailable, using raw poem: %s", e or type(e).__name__)
            return None

    # -- step 2 ---------------------------------------------------------------------------------
    def scores(self, text: str, reading: dict | None = None) -> np.ndarray:
        """Score every painting: weighted views for the poem itself, plus the LLM reading if there is one."""
        V = self.index.vectors
        q = embedder.embed_query(text, raw_poem=True)
        if V.ndim == 2:                                   # an index built before the poetic views
            scores = V @ q
        else:
            w = np.asarray(self.s.view_weights, dtype=np.float32)
            scores = (V @ q) @ (w / w.sum())
        if reading:
            rq = embedder.embed_query(reading_to_text(reading))
            a = self.s.reading_weight
            scores = (1 - a) * scores + a * ((V[:, 0] if V.ndim == 3 else V) @ rq)
            want_themes = _tags(reading, "themes")
            want_feel = _tags(reading, "mood", "emotions")
            want_sym = _tags(reading, "symbols")
            for i, p in enumerate(self.index.paintings):
                r = p.get("reading")
                if not r or r.get("source") == "metadata":
                    continue
                scores[i] += 0.025 * len(want_themes & _tags(r, "themes")) \
                    + 0.015 * len(want_feel & _tags(r, "mood", "emotions")) \
                    + 0.01 * len(want_sym & _tags(r, "symbols"))
        # famous works get a small lift, so between two equally fitting paintings the one visitors
        # recognise wins (log scale: Mona Lisa ~ +0.04, a lesser-known work ~ +0.01)
        return scores + self.index.fame_bonus

    def retrieve(self, text: str, reading: dict | None, k: int, exclude: set[str] = frozenset()):
        scores = self.scores(text, reading)
        scores[self.index.hidden] = -np.inf          # explicit works flagged by the VLM at indexing
        order = np.argsort(-scores)
        out = []
        for i in order:
            if self.index.paintings[i]["id"] in exclude:
                continue
            out.append((int(i), float(scores[i])))
            if len(out) >= k:
                break
        return out

    # -- step 3 ---------------------------------------------------------------------------------
    def rerank(self, text: str, cands: list[tuple[int, float]]):
        if not (self.s.llm_enabled and self.s.use_vlm_rerank) or len(cands) < 2:
            return cands, None
        top = cands[: self.s.rerank_k]
        content = [{"type": "text", "text": f"القصيدة:\n{text}\n\nاللوحات:"}]
        for n, (i, _) in enumerate(top, 1):
            p = self.index.paintings[i]
            img = p.get("thumb") or p["image"]
            content.append({"type": "text", "text": f"لوحة {n}: «{p.get('title_ar') or p['title']}» — {p['artist']}"})
            content.append({"type": "image_url", "image_url": {"url": img}})
        try:
            ans = chat_json(self.s.rerank_model, RERANK_SYSTEM, content, max_tokens=400, temperature=0.2,
                            fail_fast=True)
            ranking = [int(x) for x in ans.get("ranking") or [ans.get("best")] if str(x).isdigit()]
            best = int(ans.get("best") or ranking[0])
            ordered = [best] + [r for r in ranking if r != best] + \
                      [n for n in range(1, len(top) + 1) if n != best and n not in ranking]
            ordered = [top[n - 1] for n in ordered if 1 <= n <= len(top)]
            return ordered + cands[len(top):], (ans.get("reason_ar") or "").strip() or None
        except Exception as e:  # noqa: BLE001
            log.warning("rerank failed, keeping vector order: %s", e)
            return cands, None

    # -- all ------------------------------------------------------------------------------------
    def match(self, text: str, alternatives: int = 4, exclude: set[str] = frozenset()) -> dict:
        reading = self.read_poem(text)
        cands = self.retrieve(text, reading, self.s.retrieve_k, exclude)
        ranked, reason = self.rerank(text, cands)
        used_llm = reading is not None or reason is not None
        best_i, best_score = ranked[0]
        best = self.index.paintings[best_i]
        if not reason:
            reason = self._template_reason(reading, best.get("reading")) or self._local_reason(text, best)
        return {
            "painting": self._public(best, best_score),
            "alternatives": [self._public(self.index.paintings[i], s) for i, s in ranked[1:1 + alternatives]],
            "reason": reason,
            "poem_reading": reading,
            "mode": "vlm" if used_llm else "local",
        }

    def _local_reason(self, text: str, painting: dict) -> str | None:
        """Without an LLM: the Arabic motifs the poem and the painting share, and one of the painting's verses."""
        r = painting.get("reading") or {}
        motifs = [m for m in (r.get("motifs_ar") or []) if isinstance(m, str)]
        if not motifs:
            return None
        q = embedder.embed_query(text, raw_poem=True)
        mv = embedder.embed_motifs(motifs)
        near = [motifs[i] for i in np.argsort(-(mv @ q))[:2]]
        out = "تلتقي القصيدة واللوحة في " + " و".join(near) + "."
        verses = [v for v in (r.get("verses_ar") or []) if isinstance(v, str)]
        if len(verses) >= 2:
            out += f" وكأن اللوحة تقول: «{verses[0]} ... {verses[1]}»"
        return out

    @staticmethod
    def _template_reason(poem_r: dict | None, art_r: dict | None) -> str | None:
        if not poem_r or not art_r:
            return None
        shared = (_tags(poem_r, "mood", "emotions", "themes") & _tags(art_r, "mood", "emotions", "themes"))
        if not shared:
            return None
        return "تلتقي القصيدة واللوحة في: " + "، ".join(sorted(shared)[:4]) + "."

    @staticmethod
    def _public(p: dict, score: float) -> dict:
        keys = ("id", "title", "title_ar", "artist", "artist_ar", "fame", "date", "style", "medium", "image",
                "thumb", "image_large", "lqip",
                "width", "height", "link", "source")
        out = {k: p.get(k) for k in keys}
        r = p.get("reading") or {}
        out["reading"] = None if r.get("source") == "metadata" else r
        out["score"] = round(score, 4)
        return out


_matcher: Matcher | None = None
_matcher_lock = threading.Lock()


def get_matcher() -> Matcher:
    global _matcher
    with _matcher_lock:
        if _matcher is None:
            _matcher = Matcher()
    return _matcher
