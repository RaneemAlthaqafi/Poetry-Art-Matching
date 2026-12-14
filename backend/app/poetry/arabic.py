"""Arabic text normalisation, built on dhad (https://github.com/dhad-ai/dhad).

Two profiles, used consistently:
  * clean():     dhad "embedding" - lossless: presentation forms to letters, tatweel and bidi controls
                 removed, harakat kept. Applied to every poem we store, show, match or recite.
  * normalize(): dhad "search" plus teh marbuta -> heh and alef maqsura -> yeh, then hamza seats
                 folded: what the full-text index stores and what queries are turned into.
"""
import re

import dhad

_TASHKEEL = re.compile(r"[ً-ْٰ]")
_NON_LETTER = re.compile(r"[^ء-ي0-9a-zA-Z]+")
_HAMZA_SEATS = str.maketrans({"ؤ": "ء", "ئ": "ء"})   # writers place hamza inconsistently: التنائي / التناءي


def clean(text: str) -> str:
    return dhad.normalize(text or "", "embedding")


def normalize(text: str) -> str:
    folded = dhad.normalize(text or "", "search", enable=["teh_marbuta_to_heh", "alef_maqsura_to_yeh"])
    return _NON_LETTER.sub(" ", folded.translate(_HAMZA_SEATS)).strip()


def tashkeel_ratio(text: str) -> float:
    letters = len(re.findall(r"[ء-ي]", text or ""))
    return len(_TASHKEEL.findall(text or "")) / letters if letters else 0.0
