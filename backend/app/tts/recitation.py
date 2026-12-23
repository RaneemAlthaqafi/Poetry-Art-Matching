"""Poem recitation with oddadmix/tiny-voca-arabic (4.5M params, ONNX, CPU, 24 kHz).

The model takes at most ~500 phonemes per call, so a poem is said one hemistich (شطر) at a time and
the pieces are joined with short pauses: a breath between the two halves of a verse and a longer one
between verses. The start and end of every piece is returned so the page can highlight the verse
being recited.

Classical poems in the library are often fully vowelled. Such text is passed to the phonemizer as is, because
the CATT diacritizer is weakest on classical poetry; unvowelled text goes through CATT.
"""
from __future__ import annotations

import hashlib
import io
import os
import json
import logging
import threading
from dataclasses import dataclass

import numpy as np
import soundfile as sf

from ..config import get_settings
from .tiny_voca_ar import arabic_frontend as af
from .tiny_voca_ar import text as tv_text
from .tiny_voca_ar.numbers import expand_numbers
from .timing import segment

log = logging.getLogger(__name__)

SAMPLE_RATE = 24000
MAX_TOKENS = 480                    # model limit is 512, keep a margin
VERSE_PAUSE = 0.95                  # seconds of silence between verses
_ARABIC_LETTER = range(0x0621, 0x064B)


def diacritic_ratio(text: str) -> float:
    letters = sum(1 for c in text if ord(c) in _ARABIC_LETTER)
    marks = sum(1 for c in text if c in af.MARKS)
    return marks / letters if letters else 0.0


def _phonemize(text: str) -> tuple[list[int], list[int]]:
    """text -> (token ids, stress). Same mapping as tiny_voca_ar.text.phonemize, but vowelled text
    skips the diacritizer. The last word keeps its vowel as written."""
    text = expand_numbers(text)
    parts = af.split_phrases(text)
    if not parts:
        raise tv_text.NothingToPronounce(text)
    phrases = [p for p, _ in parts]
    diacritized = phrases if diacritic_ratio(text) >= 0.45 else tv_text._diacritized(phrases)
    res = af.phonemize(text, diacritized, poetry=True)
    symbols, stress = [], []
    for x in res.phones:
        if x.p == "^": s = tv_text.BOS
        elif x.p == "$": s = tv_text.EOS
        elif x.p == " ": s = tv_text.SP
        elif x.word < 0: s = tv_text._PUNCT_MAP.get(x.p, ",")
        else: s = x.p
        if s in tv_text.PUNCTUATION and symbols and symbols[-1] in tv_text.PUNCTUATION:
            continue
        if s in tv_text.PUNCTUATION and symbols and symbols[-1] == tv_text.SP:
            symbols.pop(); stress.pop()
        symbols.append(s); stress.append(x.stress)
    if not any(s in tv_text.PHONE_SET for s in symbols):
        raise tv_text.NothingToPronounce(text)
    return [tv_text.SYMBOL_TO_ID[s] for s in symbols], stress


@dataclass
class Segment:
    verse: int        # verse index in the poem
    part: int         # 0 = صدر (first half), 1 = عجز (second half)
    start: float      # seconds
    end: float


class Reciter:
    def __init__(self):
        self.s = get_settings()
        self._session = None
        self._lock = threading.Lock()

    def _load(self):
        if self._session is None:
            import onnxruntime as ort
            from huggingface_hub import hf_hub_download
            path = hf_hub_download(self.s.tts_repo, "onnx/model.onnx")
            opts = ort.SessionOptions()
            opts.intra_op_num_threads = self.s.tts_threads
            self._session = ort.InferenceSession(path, opts, providers=["CPUExecutionProvider"])
            log.info("tiny-voca-arabic loaded from %s", path)
        return self._session

    def _run(self, text: str, speed: float, shift: float, rng: float) -> np.ndarray:
        ids, stress = _phonemize(text)
        if len(ids) > MAX_TOKENS:
            raise _TooLong
        one = lambda v: np.array([v], dtype=np.float32)
        with self._lock:                # onnxruntime sessions are thread-safe, but CPU is shared
            audio, _ = self._load().run(None, {
                "tokens": np.array([ids], dtype=np.int64), "stress": np.array([stress], dtype=np.int64),
                "voice": np.array([0], dtype=np.int64), "speed": one(speed),
                "pitch_shift": one(shift), "pitch_range": one(rng)})
        return np.asarray(audio[0], dtype=np.float32)

    def _say(self, text: str, speed: float) -> np.ndarray:
        """One phrase in the model's own voice."""
        try:
            return self._run(text, speed, 0.0, self.s.tts_pitch_range)
        except _TooLong:                # very long line: split at the middle word
            words = text.split()
            if len(words) < 2:
                raise
            mid = len(words) // 2
            return np.concatenate([self._say(" ".join(words[:mid]), speed),
                                   np.zeros(int(0.15 * SAMPLE_RATE), np.float32),
                                   self._say(" ".join(words[mid:]), speed)])

    def audio_path(self, key: str):
        return self.s.cache_dir / "audio" / f"{key}.wav"

    def recite(self, verses: list[list[str]], speed: float | None = None) -> tuple[str, list[Segment]]:
        """verses: [[صدر, عجز], ...] (one item for free verse). Each verse is said in one breath, the
        two halves joined by a short pause, the last word with its vowel as written. Returns (cache key,
        segments); the WAV is at audio_path(key)."""
        speed = speed or self.s.tts_speed
        key = hashlib.sha256(json.dumps([verses, speed, self.s.tts_pitch_range, "verse-5"],
                                        ensure_ascii=False).encode()).hexdigest()[:24]
        wav_path = self.audio_path(key)
        meta_path = wav_path.with_suffix(".json")
        if wav_path.exists() and meta_path.exists():
            os.utime(wav_path)      # heard again: the cache keeps what is used
            return key, [Segment(**d) for d in json.loads(meta_path.read_text("utf-8"))]

        pieces, segs, t = [np.zeros(int(0.3 * SAMPLE_RATE), np.float32)], [], 0.3
        for vi, verse in enumerate(verses):
            halves = [h.strip() for h in verse if h and h.strip()]
            if not halves:
                continue
            try:
                audio = self._say(" ، ".join(halves), speed)
            except tv_text.NothingToPronounce:
                continue
            for pi, (a, b) in enumerate(segment(audio, halves)):
                segs.append(Segment(vi, pi, round(t + a, 3), round(t + b, 3)))
            gap = np.zeros(int(VERSE_PAUSE * SAMPLE_RATE), np.float32)
            pieces += [audio, gap]
            t += (len(audio) + len(gap)) / SAMPLE_RATE
        if not segs:
            raise ValueError("nothing to recite")
        audio = np.concatenate(pieces)
        peak = float(np.max(np.abs(audio))) or 1.0
        audio = (audio / peak * 0.9).astype(np.float32)
        buf = io.BytesIO()
        sf.write(buf, audio, SAMPLE_RATE, format="WAV", subtype="PCM_16")
        wav_path.write_bytes(buf.getvalue())
        meta_path.write_text(json.dumps([s.__dict__ for s in segs]), "utf-8")
        self._trim()
        return key, segs

    def _trim(self):
        """The audio cache stays under AUDIO_CACHE_MB: every 50th new recitation, the ones heard
        longest ago go until a tenth of the room is free again. Anything removed is simply made anew."""
        self._written = getattr(self, "_written", 0) + 1
        if self._written % 50 != 1:
            return
        limit = self.s.audio_cache_mb * 1024 * 1024
        files = sorted(((f.stat().st_mtime, f.stat().st_size, f) for f in (self.s.cache_dir / "audio").glob("*.wav")),
                       key=lambda x: x[0])
        total = sum(size for _, size, _ in files)
        for _, size, f in files:
            if total <= limit * 0.9:
                break
            f.unlink(missing_ok=True)
            f.with_suffix(".json").unlink(missing_ok=True)
            total -= size


class _TooLong(Exception):
    pass


_reciter: Reciter | None = None


def get_reciter() -> Reciter:
    global _reciter
    if _reciter is None:
        _reciter = Reciter()
    return _reciter
