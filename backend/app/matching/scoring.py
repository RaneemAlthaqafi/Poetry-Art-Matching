"""Score refinements on top of the embedding similarity, kept apart from engine.py's plumbing.

Both readings (the poem's, imagined by the LLM; the painting's, seen by the VLM) carry mood, emotions
and themes in one Arabic vocabulary. From them each side gets a "register" (grief, joy and wine, love,
war, sacred), and a painting whose register contradicts the poem's steps back: an elegy is not met by
a feast, a love poem not by a battle. Pure set lookups on precomputed arrays: well under a millisecond.

Measured with scripts/eval_judge.py (genre-balanced poems, VLM judge 1-5, diversity on 300 more).
"""
from __future__ import annotations

import re

import numpy as np

_W = lambda s: frozenset(s.split())  # noqa: E731
REGISTERS: dict[str, frozenset[str]] = {
    "grief": _W("رثاء موت فقد حزن أسى جنائزي مأساوي كآبة كئيب فاجعة لوعة نحيب بكاء حداد فناء يأس انكسار "
                "تراجيدي ألم حزين حزن_عميق موت_والفناء رثاء_الفقيد مأتم ثكل وجع"),
    "joy": _W("فرح بهجة مرح احتفال سرور نشوة طرب مجلس_الطرب ابتهاج سعادة عيد انتشاء خمر_والنديم احتفالي "
              "مبهج بهيج صخب_احتفالي لهو عيد_والفرح خمر"),
    "love": _W("غزل حب شوق عشق جمال_المرأة حب_العذري هيام رغبة دلال وله غرام صبابة رومانسية حنان_العشق "
               "إغواء حسية لقاء"),
    "war": _W("حرب فروسية حماسة معركة ملحمي قتال بطولة بأس عنف دموي وصف_المعركة"),
    "sacred": _W("دين قدسية قداسة خشوع روحانية إيمان توبة_والمناجاة تسليم إجلال روحاني ابتهال صلاة"),
}
# (poem register, painting register): pairs the judge scores as plain mismatches
CONTRADICTIONS = (("grief", "joy"), ("joy", "grief"), ("love", "war"), ("love", "sacred"), ("joy", "sacred"))


def _labels(r: dict | None) -> list[str]:
    out = []
    for k in ("themes", "mood", "emotions"):
        for t in (r or {}).get(k) or []:
            t = re.sub(r"^ال", "", str(t).strip())
            out.append(re.sub(r"\s+", "_", t))
            if " " in t:                              # "حزن خفي" also counts as "حزن"
                out += [re.sub(r"^و?ال", "", w) for w in t.split()]
    return out


def register(r: dict | None) -> np.ndarray:
    """Strength of each register in a reading, 0..1 (two matching labels saturate it)."""
    labels = _labels(r)
    return np.array([min(1.0, sum(t in lex for t in labels) / 2) for lex in REGISTERS.values()],
                    dtype=np.float32)


_ORDER = {name: i for i, name in enumerate(REGISTERS)}
_cache: dict[int, np.ndarray] = {}


def painting_registers(paintings: list[dict]) -> np.ndarray:
    key = id(paintings)
    if key not in _cache:
        _cache[key] = np.stack([register(p.get("reading")) for p in paintings])
    return _cache[key]


def contradiction(reading: dict | None, paintings: list[dict]) -> np.ndarray:
    """How much each painting's register contradicts the poem's, 0..1 (scaled by settings in engine)."""
    out = np.zeros(len(paintings), dtype=np.float32)
    if not reading:
        return out
    poem, art = register(reading), painting_registers(paintings)
    for a, b in CONTRADICTIONS:
        ia, ib = _ORDER[a], _ORDER[b]
        if poem[ia] > 0 and poem[ib] == 0:      # a poem that holds both (wine and lament) forbids neither
            out += poem[ia] * art[:, ib] * (1 - art[:, ia])
    return np.minimum(out, 1.0)


def agreement(reading: dict | None, paintings: list[dict]) -> np.ndarray:
    """Shared register, 0..1: a soft genre prior broader than exact shared labels."""
    if not reading:
        return np.zeros(len(paintings), dtype=np.float32)
    poem, art = register(reading), painting_registers(paintings)
    return np.minimum((art * poem[None, :]).sum(1), 1.0).astype(np.float32)
