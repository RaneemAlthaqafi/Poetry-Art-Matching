"""Word meanings and the occasion of a poem, quoted from the classical commentaries.

notes.json holds the commentators' own words, copied from the passage on the very verse. It is keyed
by the verse itself (letters only), so it survives a rebuild of the library and serves every copy of a
poem. A poem no commentator reached simply has nothing here.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

_MARKS = re.compile("[\u0610-\u061a\u064b-\u065f\u0670\u0640]")
_LETTERS = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ؤ": "و", "ئ": "ي", "ة": "ه"})


def letters(s: str) -> str:
    """The bare letters of a verse: no marks, one form of alif, single spaces."""
    return re.sub("[^\u0621-\u064a]+", " ", _MARKS.sub("", s).translate(_LETTERS)).strip()


@lru_cache(1)
def _notes() -> dict:
    return json.loads((Path(__file__).parent / "notes.json").read_text(encoding="utf-8"))


def _place(tokens: list[str], w: int, n: int, word: str) -> int | None:
    """Where the word stands in this copy, whose punctuation may differ from the copy it was placed on."""
    found = [i for i in range(len(tokens) - n + 1) if letters(" ".join(tokens[i:i + n])) == word]
    return w if w in found else found[0] if len(found) == 1 else None


def explain(verses: list[list[str]], poet: str = "") -> dict:
    """{occasion, words}; a word is placed by verse, hemistich and its number among the words there.
    The occasion is told only of its own poet's poem: others opened theirs with the same verse."""
    if not verses:
        return {"occasion": None, "words": []}
    notes = _notes()
    src = notes["sources"]
    words = []
    for v, verse in enumerate(verses):
        for h, w, n, word, head, text, s, *_page in notes["verses"].get(letters(" ".join(verse)), ()):
            at = _place(verse[h].split(), w, n, word) if h < len(verse) else None
            if at is not None:
                words.append({"v": v, "h": h, "w": at, "n": n, "head": head, "text": text, "source": src[s]})
    occ = notes["occasions"].get(letters(" ".join(verses[0])))
    if occ and occ[2] not in letters(poet):
        occ = None
    return {"occasion": {"text": occ[0], "source": src[occ[1]]} if occ else None, "words": words}
