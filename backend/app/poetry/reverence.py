"""Poems that mention the Prophet Muhammad (peace be upon him) are not paired with a painting.

Out of respect, no image is shown next to them: the match is withheld and the page explains why.
The check runs on normalised text (no diacritics, unified letter forms), so spelling variants match,
and it is deliberately broad: a poem withheld by mistake only loses its painting.
"""
from __future__ import annotations

import re

from .arabic import normalize

MESSAGE = ("تذكر هذه القصيدة النبي محمداً صلى الله عليه وسلم، فلم نضع بجانبها لوحة "
           "احتراماً لمقامه وتوقيراً له. يمكنك الاستماع إلى إلقائها وقراءتها كاملة.")

# names and titles (normalised spelling); prefixes و ف ب ك ل are allowed before each
_WORDS = ["محمد", "المصطفي", "الرسول", "النبي", "نبينا", "رسولنا"]
_PHRASES = [
    "رسول الله", "خير الانام", "خير البريه", "خير الوري", "خير الخلق", "خير البشر", "سيد المرسلين",
    "سيد الخلق", "سيد الانبياء", "سيد الكونين", "خاتم الانبياء", "خاتم الرسل", "خاتم النبيين",
    "احمد المختار", "الهادي البشير", "حبيب الله", "شفيع الوري", "طه الامين", "يا طه",
    "صلي الله عليه", "عليه الصلاه والسلام", "صلوات الله عليه", "صلوا عليه", "صاحب الشفاعه",
]


def _alternatives(term: str) -> str:
    alts = [re.escape(term)]
    if term.startswith("ال"):                         # ل + ال is written لل: للرسول، للنبي
        alts.append("ل" + re.escape(term[1:]))
    return "|".join(alts)


_PATTERN = re.compile(
    r"(?:^| )(?:و|ف)?(?:ب|ك|ل)?(?:" + "|".join(_alternatives(t) for t in _WORDS + _PHRASES) + r")(?= |$)")
_TITLES = re.compile(r"البرده|المولد النبوي|المديح النبوي|المدائح النبويه|مدح الرسول|الهمزيه النبويه")
_MARKS = re.compile(r"[ﷺﷻ]|صلعم")         # ﷺ and its abbreviations, checked before normalising


def mentions_prophet(*texts: str | None, title: str | None = None) -> bool:
    if title and _TITLES.search(normalize(title)):
        return True
    for t in (*texts, title):
        if not t:
            continue
        if _MARKS.search(t) or _PATTERN.search(normalize(t)):
            return True
    return False
