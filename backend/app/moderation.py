"""What may not appear in a public dedication: ways to reach a person (links, emails, phone numbers)
and abuse. Deliberately small and local: a word list and a few patterns, no service, no model.

It is a first line, not the only one: every public dedication can be reported by its readers and is
hidden after a few reports until someone reviews it (see app/wall.py).
"""
from __future__ import annotations

import re

from .poetry.arabic import normalize

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_URL = re.compile(
    r"https?://|www\.|\b[\w-]+\.(?:com|net|org|io|me|sa|co|app|ly|gg|tv|info|xyz|link|site|online|store|shop|ae|eg|uk)\b"
    r"|\b(?:wa\.me|t\.me|bit\.ly)\b", re.I)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE = re.compile(r"(?:\+|00)?\d(?:[\s\-.()]{0,2}\d){6,}")      # seven digits or more in a row
_REPEATS = re.compile(r"(.)\1{2,}")                                 # كلللب -> كلب
_PREFIX = re.compile(r"^(?:يا|وال|بال|لل|ال|و)")   # not ب ك ل ف alone: بنيك is "your sons"

# Normalised spelling (see poetry.arabic.normalize). Only words that are abuse wherever they stand:
# words that classical poems use in their plain sense (كلب، حمار، خنزير...) are matched only as an
# address ("يا كلب"), never alone.
_WORDS = {
    "شرموط", "شرموطه", "شراميط", "عاهر", "عاهره", "عواهر", "قحبه", "قحاب", "منيوك", "منيوكه", "متناك", "متناكه",
    "انيك", "انيكك", "ينيكك", "كسمك", "كسختك", "كسمكم", "زبي", "طيز", "طيزك", "معرص", "ديوث", "خراء",
    "fuck", "fucking", "fucker", "motherfucker", "shit", "bitch", "bitches", "whore", "slut", "cunt",
    "pussy", "asshole", "bastard", "nigger", "nigga", "faggot", "porn", "nudes",
}
_PHRASES = [
    "يا كلب", "يا كلبه", "يا حمار", "يا حماره", "يا خنزير", "يا حيوان", "يا زباله", "يا وسخ", "يا وسخه", "يا حقير",
    "يا حقيره", "يا واطي", "يا سافل", "يا سافله", "يا غبي", "يا غبيه", "يا تافه", "ابن الكلب", "بنت الكلب", "ابن كلب",
    "بنت كلب", "ابن الحرام", "بنت الحرام", "ابن حرام", "ابن العاهره", "ابن الشرموطه", "ابن القحبه", "كس امك", "كس اختك",
    "يلعن ابوك", "يلعن امك", "العن ابوك", "الله يلعنك", "اقتلك", "ساقتلك", "راح اذبحك", "بذبحك", "اذبحك",
    "kill yourself", "son of a bitch",
]
_PHRASE_RE = re.compile(r"(?:^| )(?:" + "|".join(re.escape(p) for p in _PHRASES) + r")(?= |$)")


def contact(text: str) -> str | None:
    """'link' | 'email' | 'phone' when the text carries a way to reach someone, else None."""
    t = (text or "").translate(_DIGITS)
    if _EMAIL.search(t):
        return "email"
    if _URL.search(t):
        return "link"
    if _PHONE.search(t):
        return "phone"
    return None


def abusive(text: str) -> bool:
    norm = _REPEATS.sub(r"\1", normalize(text or "").lower())
    if _PHRASE_RE.search(norm):
        return True
    for w in norm.split():
        if w in _WORDS or _PREFIX.sub("", w, count=1) in _WORDS:
            return True
    return False
