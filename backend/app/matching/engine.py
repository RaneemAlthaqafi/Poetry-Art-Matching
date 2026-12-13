"""Poem -> painting matching.

  1. reading   LLM imagines the painting the poem would be (metaphor -> imagery).      ~1-2 s
  2. retrieve  embed the reading, cosine against the painting index, small bonus for
               shared themes/moods/symbols.                                               ~50 ms
  3. rerank    a VLM looks at the top candidates' images next to the poem, picks the
               best one and writes why, in Arabic.                                        ~2-4 s

Each step degrades gracefully: without an API key the raw poem is embedded directly against the
paintings' metadata readings, and the top cosine hit wins.
"""
from __future__ import annotations

import json
import logging
import re
import threading

import numpy as np

from ..config import get_settings
from ..llm import chat_json
from . import embedder
from .prompts import RERANK_SYSTEM, reading_to_text
from .readings import poem_reading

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
        try:
            return poem_reading(text)
        except Exception as e:  # noqa: BLE001 - any LLM failure falls back to the raw poem
            log.warning("poem reading failed, using raw poem: %s", e)
            return None

    # -- step 2 ---------------------------------------------------------------------------------
    def retrieve(self, text: str, reading: dict | None, k: int, exclude: set[str] = frozenset()):
        q = embedder.embed_query(reading_to_text(reading) if reading else text, raw_poem=reading is None)
        scores = self.index.vectors @ q
        if reading:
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
        scores += self.index.fame_bonus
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
            ans = chat_json(self.s.rerank_model, RERANK_SYSTEM, content, max_tokens=400, temperature=0.2)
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
        best_i, best_score = ranked[0]
        best = self.index.paintings[best_i]
        if not reason:
            reason = self._template_reason(reading, best.get("reading"))
        return {
            "painting": self._public(best, best_score),
            "alternatives": [self._public(self.index.paintings[i], s) for i, s in ranked[1:1 + alternatives]],
            "reason": reason,
            "poem_reading": reading,
            "mode": "vlm" if self.s.llm_enabled else "basic",
        }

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
