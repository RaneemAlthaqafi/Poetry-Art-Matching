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
import time

from concurrent.futures import ThreadPoolExecutor

import numpy as np

from ..config import get_settings
from ..poetry.arabic import normalize
from ..llm import chat_json
from . import embedder, scoring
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


# Scenes of Christ, the Virgin, saints, angels and the prophets (Moses, Abraham...). Islam avoids
# depicting prophets, the same reverence that withholds paintings from poems on the Prophet, and
# devotional Christian art beside Arabic poetry reads as a mismatch. Hidden, never deleted.
_RELIGIOUS_TITLE = re.compile(
    r"\b(christ|jesus|crucifixion|crucified|madonna|virgin|saints?|st|apostles?|annunciation|nativity|"
    r"piet[aà]|lamentation|entombment|resurrection|holy|deposition|descent from the cross|angels?|"
    r"altarpiece|adoration|last supper|calvary|golgotha|evangelists?|magdalene?|trinity|ascension|"
    r"assumption|theotokos|transfiguration|flagellation|ecce homo|john the baptist|prodigal son|samaritan|"
    r"emmaus|lazarus|moses|abraham|isaac|ishmael|hagar|noah|adam and eve|david|goliath|solomon|jonah|elijah|"
    r"elisha|joseph|jacob|esau|rachel|rebecca|sarah|lot|jeremiah|isaiah|ezekiel|daniel|job|aaron|zacharias|"
    r"zechariah|saul|samuel|bathsheba|tobias|tobit|gideon|esther|ruth|delilah|samson|holofernes|belshazzar|"
    r"nebuchadnezzar|jezebel|judith|susanna|salome|old testament|the cross|crown of thorns|passion|"
    r"pentecost|last judgment|simeon|pandemonium|sacraments?|pilgrims? to emmaus|massacre of the innocents|flight into egypt)\b",
    re.I)
_RELIGIOUS_SCENE = re.compile(
    r"\b(Christ|Jesus|Virgin Mary|Madonna|Crucifixion|crucifix|halos?|haloes|saints?|angels?|apostles?|"
    r"biblical|Bible|Old Testament|Moses|Abraham|Joseph|Jacob|Jeremiah|David|Solomon|prophets?)\b", re.I)


# The same reverence for the miniatures of the Islamic world and of India, which museums hold by the
# thousand: the Prophet, his family and the prophets under their Arabic and Persian names, and the
# gods and holy figures of other faiths. Museum subject tags ("Christ", "Saints") count like the title.
_SACRED_TITLE = re.compile(
    r"\b(muhammad|mohammed|mahomet|prophets?|mi'?raj|buraq|imams?|husayn|hussein|kaaba|ka'ba|gabriel|jibra'?il|"
    r"archangel|yusuf|sulayman|ibrahim|musa|maryam|khizr|khidr|qur'?an|koran|bible|biblical|gospel|baptism|"
    r"god the father|holy family|virgin and child|martyrdom|krishna|vishnu|shiva|rama|radha|durga|ganesha?|"
    r"hanuman|lakshmi|parvati|brahma|buddha|bodhisattva|jina|tirthankara|ramayana|deity|deities|goddess)\b", re.I)


def depicts_religious_figures(p: dict) -> bool:
    named = " | ".join([p.get("title") or "", *(p.get("tags") or [])])
    return bool(_RELIGIOUS_TITLE.search(named) or _SACRED_TITLE.search(named)
                or _RELIGIOUS_SCENE.search((p.get("reading") or {}).get("scene_en") or ""))


# Paintings whose subject is a horse or a rider. Poem readings tend to imagine a knight for any
# classical poem of pride, so these won far more often than the poems call for; they now need the
# poem itself to speak of horses or battle (scripts/eval_matching.py, method "gated").
_HORSE_ART = re.compile(r"\b(horses?(?!-drawn)|equestrian|horseback|cavalry|riders?|mounted|steeds?|stallions?|mares?|"
                        r"cuirassier|hussar|jockeys?)\b", re.I)
_HORSE_STEMS = ("خيل خيول خيال فرس افراس حصان احصنه جواد جياد صهيل سرج سروج لجام عنان اعنه ركاب "
                "فارس فرسان فوارس مهر امهار كميت ادهم سابح سوابح طمر عاديات صافنات مطهم شوازب حافر "
                "حوافر حرب حروب معركه معارك وغي هيجاء سيف سيوف رمح رماح قنا كتيبه كتائب جيش جيوش "
                "غاره طعان نزال قتال فتح غزو ابطال بطل كمي كماه اجناد جند جنود اسنه سنان درع دروع "
                "ضراب طعن صارم صوارم مهند").split()
_HORSE_POEM = re.compile(r"(?:^|\s)(?:و|ف)?(?:ب|ل|ك)?(?:ال)?(?:" + "|".join(_HORSE_STEMS)
                         + r")(?:ه|ها|هم|هن|نا|ك|كم|ي|يه)?(?=\s|$)")


def shows_horses(p: dict) -> bool:
    scene = (p.get("reading") or {}).get("scene_en") or ""
    lead = re.split(r"(?<=[.!?])\s", scene, maxsplit=1)[0]   # the subject, not a horse in the distance
    return bool(_HORSE_ART.search(p.get("title") or "") or _HORSE_ART.search(lead))


def speaks_of_horses(text: str) -> bool:
    return bool(_HORSE_POEM.search(normalize(text)))


_BATTLE_THEMES = {"حرب", "فروسية", "حماسة"}


def horses_welcome(text: str, reading: dict | None = None) -> bool:
    """Horse and rider paintings suit a poem whose opening speaks of horses or battle, or whose reading
    names war or chivalry among its themes. A single battle verse deep in a love poem is not enough:
    «أراك عصي الدمع» boasts of spears in its second half and was getting equestrian kings."""
    if speaks_of_horses(embedder._head(text)):
        return True
    return bool(reading) and bool(_tags(reading, "themes") & _BATTLE_THEMES) and speaks_of_horses(text)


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
                                or (s.hide_religious_art and depicts_religious_figures(p))
                                for p in self.paintings], dtype=bool)
        self.shown = int((~self.hidden).sum())
        self.horses = np.array([shows_horses(p) for p in self.paintings], dtype=bool)
        # each painting's labels as sets, made once: scores() compares them with the poem's on every match
        self.labels = [None if not p.get("reading") or p["reading"].get("source") == "metadata" else
                       (_tags(p["reading"], "themes"), _tags(p["reading"], "mood", "emotions"),
                        _tags(p["reading"], "symbols")) for p in self.paintings]
        # CSLS hub correction from scripts/hubness.py: paintings near every poem are lowered a little
        hub_path = s.index_dir / "hubness.npy"
        hub = np.load(hub_path) if hub_path.exists() else None
        self.hub = hub.astype(np.float32) if hub is not None and len(hub) == len(self.paintings) \
            else np.zeros(len(self.paintings), dtype=np.float32)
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
            embedder.embed_query(text, raw_poem=True)
            return None
        # the user never waits long: past the timeout the call keeps running in the background and
        # caches its reading on disk, so the next visitor to this poem gets the better match
        start = time.monotonic()
        fut = _READER.submit(poem_reading, text, True)
        embedder.embed_query(text, raw_poem=True)        # the local half, while the model reads
        try:
            return fut.result(timeout=max(0.1, self.s.poem_reading_timeout - (time.monotonic() - start)))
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
            # shared labels add a little, capped: the reading hands out broad labels (pride, chivalry)
            # to most classical poems, and uncapped they outweighed meaning (kings on horseback won)
            want_themes = _tags(reading, "themes")
            want_feel = _tags(reading, "mood", "emotions")
            want_sym = _tags(reading, "symbols")
            w, cap = self.s.tag_weight, self.s.tag_cap
            if w > 0:
                for i, labels in enumerate(self.index.labels):
                    if labels is None:
                        continue
                    bonus = 0.025 * len(want_themes & labels[0]) + 0.015 * len(want_feel & labels[1]) \
                        + 0.01 * len(want_sym & labels[2])
                    if bonus:
                        scores[i] += w * min(bonus, cap)
            scores = scores + self._register_terms(reading)
        # famous works get a small lift, so between two equally fitting paintings the one visitors
        # recognise wins (log scale: Mona Lisa ~ +0.04, a lesser-known work ~ +0.01)
        if self.s.horse_penalty and not horses_welcome(text, reading):
            scores = scores - self.s.horse_penalty * self.index.horses
        return scores + self.index.fame_bonus

    def _register_terms(self, reading: dict) -> np.ndarray:
        """Mood/genre cross-check of the two readings (scoring.py): contradictions step back."""
        out = np.zeros(len(self.index.paintings), dtype=np.float32)
        if self.s.contradiction_penalty:
            out -= self.s.contradiction_penalty * scoring.contradiction(reading, self.index.paintings)
        if self.s.register_bonus:
            out += self.s.register_bonus * scoring.agreement(reading, self.index.paintings)
        return out

    def retrieve(self, text: str, reading: dict | None, k: int, exclude: set[str] = frozenset(),
                 recent: set[str] = frozenset()):
        # hubs step back; the rest are never lifted (a centred correction raised odd outliers)
        scores = self.scores(text, reading) - self.s.hub_weight * np.maximum(self.index.hub, 0)
        # paintings this visitor saw lately step back a little: still chosen when clearly the best
        for pid in recent:
            i = self.index.by_id.get(pid)
            if i is not None:
                scores[i] -= self.s.recent_penalty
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
    def match(self, text: str, alternatives: int = 4, exclude: set[str] = frozenset(),
              recent: set[str] = frozenset()) -> dict:
        reading = self.read_poem(text)
        cands = self.retrieve(text, reading, self.s.retrieve_k, exclude, recent)
        ranked, reason = self.rerank(text, cands)
        used_llm = reading is not None or reason is not None
        best_i, best_score = ranked[0]
        best = self.index.paintings[best_i]
        if not reason:
            reason = self._local_reason(text, best, shared=self._shared(reading, best.get("reading")))
        return {
            "painting": self._public(best, best_score),
            "alternatives": [self._public(self.index.paintings[i], s) for i, s in ranked[1:1 + alternatives]],
            "reason": reason,
            "poem_reading": reading,
            "mode": "vlm" if used_llm else "local",
        }

    def _local_reason(self, text: str, painting: dict, shared: list[str] | None = None) -> str | None:
        """What the poem and the painting share (feelings from the reading, else the nearest Arabic
        motifs), then a verse written for the painting, so the reason itself sounds like poetry."""
        r = painting.get("reading") or {}
        near = shared or []
        motifs = [m for m in (r.get("motifs_ar") or []) if isinstance(m, str)]
        if not near and motifs:
            q = embedder.embed_query(text, raw_poem=True)
            mv = embedder.embed_motifs(motifs)
            near = [motifs[i] for i in np.argsort(-(mv @ q))[:2]]
        if not near:
            return None
        joined = near[0] if len(near) == 1 else "، ".join(near[:-1]) + " و" + near[-1]
        out = "تلتقي القصيدة واللوحة في " + joined + "."
        verses = [v for v in (r.get("verses_ar") or []) if isinstance(v, str)]
        if len(verses) >= 2:
            out += f" وكأن اللوحة تقول: «{verses[0]} ... {verses[1]}»"
        return out

    @staticmethod
    def _shared(poem_r: dict | None, art_r: dict | None) -> list[str]:
        """Feelings and themes the poem's reading and the painting's reading both name, in the poem's order."""
        if not poem_r or not art_r:
            return []
        art = _tags(art_r, "mood", "emotions", "themes")
        out = []
        for key in ("emotions", "mood", "themes"):
            for t in poem_r.get(key) or []:
                bare = re.sub(r"^ال", "", str(t).strip())
                if bare and " " not in bare and bare in art and "ال" + bare not in out:
                    out.append("ال" + bare)               # "تلتقي ... في الحنين والفراق"
        return out[:3]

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
