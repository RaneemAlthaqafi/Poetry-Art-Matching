"""A word cut between the two halves of a verse (البيت المدوّر), as in «... الزما» «ن ...»: found, and said whole.

Nothing in the text marks it, so the pieces are weighed against the word they make: words.db holds how often each
word occurs in the library (scripts/build_words.py). For the voice only: the page keeps the verse as it is written.
"""
from __future__ import annotations

import math
import re
import sqlite3
import threading
from pathlib import Path

from .tiny_voca_ar.arabic_frontend import MARKS, SHADDA

WORDS = Path(__file__).with_name("words.db")
SURE = 2.5                      # log10 of how much likelier one word is than the two pieces side by side
_WORD = re.compile("[\u0621-\u064a]+")
_local = threading.local()


def bare(text: str) -> str:
    return "".join(c for c in text if c not in MARKS and c != "ـ")


def _count(word: str) -> int:
    if not hasattr(_local, "db"):
        _local.db = sqlite3.connect(f"{WORDS.as_uri()}?mode=ro&immutable=1", uri=True)
    r = _local.db.execute("SELECT n FROM words WHERE w=?", (word,)).fetchone()
    return r[0] if r else 0


def _joined(a: str, b: str) -> str | None:
    """The one word that `a` and `b` are pieces of, or None when they are two words."""
    x, y = bare(a), bare(b)
    if not _WORD.fullmatch(x) or not _WORD.fullmatch(y) or "و" in (x, y):
        return None
    whole = _count(x + y)
    if len(y) == 1 and y == x[-1] and _count(x) > whole:      # «الحبْ» «بُ»: one doubled letter, written twice
        stem = a.rstrip("ـ")
        while stem and stem[-1] in MARKS:
            stem = stem[:-1]
        return stem + SHADDA + "".join(c for c in b if c in MARKS and c != SHADDA)
    if not whole:
        return None
    alone = lambda w: 0.5 if len(w) == 1 else _count(w) + 0.5
    if math.log10(whole * _count("") / alone(x) / alone(y)) < SURE:
        return None
    return a.rstrip("ـ") + b.lstrip("ـ")


def rejoin(halves: list[str]) -> tuple[list[str], bool]:
    """The halves with a word cut between them given whole to the first, and whether there was one."""
    if len(halves) != 2:
        return halves, False
    first, second = halves[0].split(), halves[1].split()
    word = _joined(first[-1], second[0]) if first and second else None
    if not word:
        return halves, False
    return [" ".join(first[:-1] + [word]), " ".join(second[1:])], True
