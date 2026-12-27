"""Vowels for the voice: a verse as the library has it -> the same verse with a mark on every letter that needs one.

Most poems are vowelled in part. The marks a person wrote always stay; a small character model fills only the
letters left bare, and it reads the written marks while doing so. It is CATT (github.com/abjadai/catt, Apache-2.0,
the encoder-only model) trained further on the vowelled verses of our own library with part of their marks hidden:
scripts/train_tashkeel.py. The verses of a poem are restored together, so that they agree on the rhyme.

The result goes to the phonemizer only. The text on the page is never changed.
"""
from __future__ import annotations

import re
import threading
from pathlib import Path

import numpy as np

from .tiny_voca_ar.arabic_frontend import (DAGGER, DAMMA, DAMMATAN, FATHA, FATHATAN, KASRA, KASRATAN, MARKS,
                                           SHADDA, SUKUN, article, complete, lengthens)

MODEL = Path(__file__).with_name("tashkeel.onnx")
PAD, BREAK = 0, 2                                                # BREAK: between the two halves of a verse
LETTER_ID = {c: i + 3 for i, c in enumerate(" شؤءذإأاضعحصطىظبدفغهجكلمنةقرستثوخيزآئ")} | {"ٱ": 10}
TAGS = [None, None, None, "", SHADDA + DAMMA, SHADDA + DAMMATAN, SHADDA + FATHA, SHADDA + FATHATAN, SHADDA + KASRA,
        SHADDA + KASRATAN, FATHATAN, KASRATAN, DAMMATAN, FATHA, KASRA, SUKUN, DAMMA, SHADDA]
TAG_ID = {frozenset(t): i for i, t in enumerate(TAGS) if t is not None}
WITH_SHADDA = [i for i, t in enumerate(TAGS) if t and SHADDA in t and len(t) > 1]
VOWEL = np.array([TAG_ID[frozenset(t) - {SHADDA}] if t is not None else 0 for t in TAGS])   # a tag without its shadda
RHYME_WEIGHT = 2.0
CAREFUL = 0.7                                                    # share of words that must read well as written
TRUST_MOST, TRUST_ALL = 3.0, 8.0                                 # log odds given to that reading over the model's
SILENT = TAG_ID[frozenset(SUKUN)]
MAX_LEN = 500                                                    # letters and spaces in one verse

_session = None
_lock = threading.Lock()


def _logits(letters: np.ndarray, marks: np.ndarray) -> np.ndarray:
    global _session
    with _lock:
        if _session is None:
            import onnxruntime as ort
            opts = ort.SessionOptions()
            opts.intra_op_num_threads = 2
            opts.enable_cpu_mem_arena = False                    # give the memory back between recitations
            _session = ort.InferenceSession(str(MODEL), opts, providers=["CPUExecutionProvider"])
        return _session.run(None, {"letters": letters, "marks": marks})[0]


def tag_of(marks: set) -> int:
    """The model's tag for a set of marks; of two vowels on one letter (a typing slip) one is kept."""
    marks = frozenset(marks) - {DAGGER}
    if marks not in TAG_ID:
        marks = frozenset(sorted(marks - {SHADDA, SUKUN})[:1]) | (marks & {SHADDA})
    return TAG_ID[marks]


def _foreign(c: str) -> bool:
    """A letter the model does not know (گ, پ, چ): its marks stay on it, untouched."""
    return c.isalpha() and c not in LETTER_ID and c != "ـ"


def read(half: str) -> list[list]:
    """[position in the text, letter, marks] for each letter; [None, " ", {}] between words."""
    out, foreign = [], False
    for k, c in enumerate(half):
        if c not in MARKS and c != "ـ":
            foreign = _foreign(c)
        if c in LETTER_ID and c != " ":
            out.append([k, c, set()])
        elif c in MARKS:                                         # some sources put a space before it: "غُصَّة ٍ"
            if out and not foreign:
                out[-1 if out[-1][0] is not None else -2][2].add(c)
        elif c != "ـ" and out and out[-1][0] is not None:
            out.append([None, " ", set()])
    return out[:-1] if out and out[-1][0] is None else out


def words(half: list[list]) -> list[list[list]]:
    """The letters of read(), by word, without the positions. The sets of marks are the same objects."""
    out: list[list[list]] = [[]]
    for k, c, m in half:
        out[-1].append([c, m]) if k is not None else out.append([])
    return [w for w in out if w]


def _as_written(w: list[list], ends_half: bool) -> tuple[list[int], bool]:
    """Read a word as it stands: the tag its spelling gives each bare letter (0 for the marked ones and for those that
    never take a mark), and whether that is possible Arabic. It is, unless the word opens on a consonant without a
    vowel, two of them meet, or one follows a long vowel where the voice does not stop."""
    marks = [m for _, m in w]
    w = complete([[c, set(m)] for c, m in w])
    a, end = article(w), len(w) - 1
    long = [lengthens(w, i) for i in range(len(w))]
    silent = [c not in "اٱىآ" and i != a and not long[i] and not m - {SHADDA, SUKUN} for i, (c, m) in enumerate(w)]
    good = True
    for i, (_, m) in enumerate(w):
        if silent[i] and not (i == end and (ends_half or SUKUN in m)):
            after_long = i > 1 and (w[i - 1][0] in "اىآ" or long[i - 1])
            good &= not (i == 0 or SHADDA in m or after_long or (silent[i - 1] and i < end))
    return [0 if marks[i] or i == a or long[i] or c in "اٱىآ" else SILENT if silent[i] else tag_of(m)
            for i, (c, m) in enumerate(w)], good


def lean(halves: list[list[list]]) -> tuple[list[int], float]:
    """What the bare letters of a verse (as in encode) mean if its writer was careful, and how far to believe it.
    Careful editions write every vowel and leave out only the sukun and what the spelling implies, so there a bare
    letter is itself a mark. A verse is taken for one of these when its words read well as they stand."""
    out, letters, marks, good = [], 0, 0, []
    for h in halves:
        ws = words(h)
        letters += sum(map(len, ws))
        marks += sum(len(m) for w in ws for _, m in w)
        for i, w in enumerate(ws):
            tags, g = _as_written(w, i == len(ws) - 1)
            good.append(g)
            out += [0] * bool(out) + (tags if g else [0] * len(tags))       # the space or break before the word
    if marks < (0.2 if all(good) else 0.3) * letters or sum(good) < CAREFUL * len(good):
        return out, 0.0
    return out, TRUST_ALL if all(good) else TRUST_MOST


def encode(halves: list[list[list]]) -> tuple[list[int], list[int]]:
    letters, marks = [], []
    for h in halves:
        if letters:
            letters.append(BREAK); marks.append(0)
        letters += [LETTER_ID[c] for _, c, _ in h]
        marks += [tag_of(m) if m - {DAGGER} else 0 for _, _, m in h]
    return letters, marks


def _batch(rows: list[list[int]]) -> np.ndarray:
    out = np.full((len(rows), max(map(len, rows))), PAD, np.int64)
    for i, r in enumerate(rows):
        out[i, :len(r)] = r
    return out


def _agree_on_rhyme(verses, scores):
    """The verses of a poem end on one vowel: each hears what the others think it is, or what was written there."""
    groups: dict[str, list[int]] = {}
    for v, halves in enumerate(verses):
        if len(halves) == 2 and halves[1] and scores[v] is not None and halves[1][-1][1] not in "اىآٱ":
            end = "".join(c for _, c, _ in halves[1][-2:])
            groups.setdefault(end if end[-1] in "هك" else end[-1], []).append(v)
    for group in groups.values():
        votes = np.zeros(len(TAGS))
        for v in group:
            written = tag_of(verses[v][1][-1][2] - {SHADDA})
            own = scores[v][-1]
            votes += (np.where(VOWEL == written, 0.0, -8.0) if written != TAG_ID[frozenset()]
                      else np.maximum([own[VOWEL == t].max(initial=-8.0) for t in VOWEL], -8.0))
        for v in group:
            scores[v][-1] += RHYME_WEIGHT * votes / len(group)


def _pieces(half: str) -> list[str]:
    """A very long line in parts the model can read, cut between words."""
    out = [""]
    for w in re.findall(r"\S+\s*|\s+", half):
        if out[-1] and len(out[-1]) + len(w) > MAX_LEN:
            out.append("")
        out[-1] += w
    return out


def restore(verses: list[list[str]], batch: int = 8) -> list[list[str]]:
    """The same verses and halves, letter for letter, with the missing marks filled in."""
    if any(sum(map(len, v)) > MAX_LEN for v in verses):
        whole = [v if sum(map(len, v)) <= MAX_LEN else None for v in verses]
        done = iter(_restore([v for v in whole if v is not None], batch))
        return [next(done) if v is not None else
                ["".join(r[0] for r in _restore([[p] for p in _pieces(h)], batch)) for h in verses[i]]
                for i, v in enumerate(whole)]
    return _restore(verses, batch)


def _restore(verses: list[list[str]], batch: int) -> list[list[str]]:
    read_verses = [[read(h) for h in v] for v in verses]
    coded = [encode([h for h in v if h]) for v in read_verses]
    scores: list = [None] * len(verses)
    todo = sorted((i for i, c in enumerate(coded) if 0 < len(c[0]) <= MAX_LEN), key=lambda i: len(coded[i][0]))
    for k in range(0, len(todo), batch):
        part = todo[k:k + batch]
        out = _logits(_batch([coded[i][0] for i in part]), _batch([coded[i][1] for i in part]))
        for row, i in zip(out, part):
            s = row[:len(coded[i][0])].astype(np.float64)
            s[:, :3] = -1e9
            s -= s.max(1, keepdims=True)
            tags, trust = lean([h for h in read_verses[i] if h])
            for t, tag in enumerate(tags):
                if tag:
                    s[t, [tag, TAG_ID[frozenset()]] if tag == SILENT else tag] += trust
            scores[i] = s - np.log(np.exp(s).sum(1, keepdims=True))
    _agree_on_rhyme(read_verses, scores)
    return [[_write(*half) for half in zip(v, r, _per_half(r, s))]
            for v, r, s in zip(verses, read_verses, scores)]


def _per_half(halves, row):
    at = 0
    for h in halves:
        yield row[at:at + len(h)] if row is not None else None
        at += len(h) + 1 if h else 0


def _write(text: str, letters: list[list], scores) -> str:
    marks = {}
    for t, (k, _, written) in enumerate(letters):
        if k is None:
            continue
        if scores is None or written - {SHADDA}:
            marks[k] = "".join(sorted(written, key=lambda m: m != SHADDA))
        elif written:                                            # a shadda without its vowel
            marks[k] = TAGS[max(WITH_SHADDA, key=lambda tag: scores[t][tag])]
        else:
            marks[k] = TAGS[int(scores[t].argmax())]
    out, foreign = [], False
    for k, c in enumerate(text):
        if c not in MARKS:
            foreign = _foreign(c) or (foreign and c == "ـ")
            out.append(c + marks.get(k, ""))
        elif foreign:
            out.append(c)
    return "".join(out)
