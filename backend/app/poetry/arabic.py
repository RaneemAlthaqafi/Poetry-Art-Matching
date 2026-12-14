"""Arabic text normalisation shared by the library builder and the search queries."""
import re

_TASHKEEL = re.compile(r"[ؐ-ًؚ-ٰٟۖ-ۭـ]")
_NON_LETTER = re.compile(r"[^ء-ي0-9a-zA-Z]+")
_MAP = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه", "ؤ": "ء", "ئ": "ء"})


def strip_tashkeel(text: str) -> str:
    return _TASHKEEL.sub("", text or "")


def normalize(text: str) -> str:
    """Letters only, no diacritics, unified alef/yaa/taa marbuta: what is indexed and searched."""
    return _NON_LETTER.sub(" ", strip_tashkeel(text).translate(_MAP)).strip()


def tashkeel_ratio(text: str) -> float:
    letters = len(re.findall(r"[ء-ي]", text or ""))
    return len(_TASHKEEL.findall(text or "")) / letters if letters else 0.0
