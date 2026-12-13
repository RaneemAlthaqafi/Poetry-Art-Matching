"""Poem recitation with oddadmix/tiny-voca-arabic (4.5M params, ONNX, CPU, 24 kHz).

The model takes at most ~500 phonemes per call, so a poem is said one hemistich (شطر) at a time and
the pieces are joined with short pauses: a breath between the two halves of a verse and a longer one
between verses. The start and end of every piece is returned so the page can highlight the verse
being recited.

Poems from Aldiwan are often fully vowelled. Such text is passed to the phonemizer as is, because
the CATT diacritizer is weakest on classical poetry; unvowelled text goes through CATT.
"""
from __future__ import annotations

import hashlib
import io
import json
import logging
import math
import threading
from dataclasses import dataclass

import numpy as np
import soundfile as sf
from scipy.signal import fftconvolve, resample_poly

from ..config import get_settings
from .tiny_voca_ar import arabic_frontend as af
from .tiny_voca_ar import text as tv_text
from .tiny_voca_ar.numbers import expand_numbers
from .timing import segment

log = logging.getLogger(__name__)

SAMPLE_RATE = 24000
MAX_TOKENS = 480                    # model limit is 512, keep a margin
VERSE_PAUSE = 0.95                  # seconds of silence between verses
BASE_PITCH_HZ = 256.0               # median pitch of the model's single voice
_ARABIC_LETTER = range(0x0621, 0x064B)


def diacritic_ratio(text: str) -> float:
    letters = sum(1 for c in text if ord(c) in _ARABIC_LETTER)
    marks = sum(1 for c in text if c in af.MARKS)
    return marks / letters if letters else 0.0


_HARAKAT = "\u064B\u064C\u064D\u064E\u064F\u0650\u0652"   # tanween, short vowels, sukun (not shadda)


def waqf(word: str) -> str:
    """The pausal form a reciter stops on: the final short vowel or tanween is dropped (sukun);
    tanween fath over alif is read as a long a; taa marbuta stops as h. «سُدولَهُ» -> «سُدولَهْ»,
    «أَعجازاً» -> «أَعجازا», «رَحمَةٌ» -> «رَحمَهْ». Long vowels at the end (لِيَبتَلي) stay."""
    w = word.rstrip()
    if not w:
        return w
    core = w.rstrip(_HARAKAT + "\u0651")
    marks = w[len(core):]
    shadda = "\u0651" if "\u0651" in marks else ""
    if "\u064B" in marks or core.endswith(("ا\u064B", "ى\u064B")):          # ـًا / ـاً
        return core.replace("\u064B", "")
    if core.endswith("ة"):
        return core[:-1] + "ه\u0652"
    if core[-1:] in "اىوي" and not shadda:                                   # long vowel: nothing to drop
        return core
    return core + shadda + "\u0652"


def _phonemize(text: str, pausal_end: bool = False) -> tuple[list[int], list[int]]:
    """text -> (token ids, stress). Same mapping as tiny_voca_ar.text.phonemize, but vowelled text
    skips the diacritizer. pausal_end: stop on the last word as a reciter does (waqf)."""
    text = expand_numbers(text)
    parts = af.split_phrases(text)
    if not parts:
        raise tv_text.NothingToPronounce(text)
    phrases = [p for p, _ in parts]
    diacritized = phrases if diacritic_ratio(text) >= 0.45 else tv_text._diacritized(phrases)
    if pausal_end and diacritized:
        words = diacritized[-1].split()
        if words:
            words[-1] = waqf(words[-1])
            diacritized = [*diacritized[:-1], " ".join(words)]
    res = af.phonemize(text, diacritized)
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

    def _run(self, text: str, speed: float, shift: float, rng: float, pausal_end: bool) -> np.ndarray:
        ids, stress = _phonemize(text, pausal_end)
        if len(ids) > MAX_TOKENS:
            raise _TooLong
        one = lambda v: np.array([v], dtype=np.float32)
        with self._lock:                # onnxruntime sessions are thread-safe, but CPU is shared
            audio, _ = self._load().run(None, {
                "tokens": np.array([ids], dtype=np.int64), "stress": np.array([stress], dtype=np.int64),
                "voice": np.array([0], dtype=np.int64), "speed": one(speed),
                "pitch_shift": one(shift), "pitch_range": one(rng)})
        return np.asarray(audio[0], dtype=np.float32)

    def _say(self, text: str, voice: dict, speed_factor: float, pausal_end: bool) -> np.ndarray:
        """One phrase in the chosen voice. The model has a single voice (about 256 Hz); a deeper voice
        lowers pitch and formants together: generate faster and higher, then play back slower."""
        formant = float(voice["formant"])
        shift = math.log(voice["pitch_hz"] / BASE_PITCH_HZ) - math.log(formant)
        speed = voice["speed"] * speed_factor / formant
        try:
            audio = self._run(text, speed, shift, voice["range"], pausal_end)
        except _TooLong:                # very long line: split at the middle word
            words = text.split()
            if len(words) < 2:
                raise
            mid = len(words) // 2
            return np.concatenate([self._say(" ".join(words[:mid]), voice, speed_factor, False),
                                   np.zeros(int(0.15 * SAMPLE_RATE), np.float32),
                                   self._say(" ".join(words[mid:]), voice, speed_factor, pausal_end)])
        if formant != 1.0:
            audio = resample_poly(audio, 100, int(round(100 * formant))).astype(np.float32)
        return audio

    def audio_path(self, key: str):
        return self.s.cache_dir / "audio" / f"{key}.wav"

    def recite(self, verses: list[list[str]], speed: float | None = None,
               woman: bool = False) -> tuple[str, list[Segment]]:
        """verses: [[صدر, عجز], ...] (one item for free verse). Each verse is said in one breath, the
        two halves joined by a short pause and the last word in pausal form (waqf). Returns (cache key,
        segments); the WAV is at audio_path(key)."""
        voice = self.s.tts_voice_female if woman else self.s.tts_voice_male
        speed_factor = (speed or 0.92) / 0.92
        key = hashlib.sha256(json.dumps([verses, speed_factor, voice, self.s.tts_reverb, "verse-waqf-1"],
                                        ensure_ascii=False).encode()).hexdigest()[:24]
        wav_path = self.audio_path(key)
        meta_path = wav_path.with_suffix(".json")
        if wav_path.exists() and meta_path.exists():
            return key, [Segment(**d) for d in json.loads(meta_path.read_text("utf-8"))]

        pieces, segs, t = [np.zeros(int(0.3 * SAMPLE_RATE), np.float32)], [], 0.3
        for vi, verse in enumerate(verses):
            halves = [h.strip() for h in verse if h and h.strip()]
            if not halves:
                continue
            try:
                audio = self._say(" ، ".join(halves), voice, speed_factor, pausal_end=True)
            except tv_text.NothingToPronounce:
                continue
            for pi, (a, b) in enumerate(segment(audio, halves)):
                segs.append(Segment(vi, pi, round(t + a, 3), round(t + b, 3)))
            gap = np.zeros(int(VERSE_PAUSE * SAMPLE_RATE), np.float32)
            pieces += [audio, gap]
            t += (len(audio) + len(gap)) / SAMPLE_RATE
        if not segs:
            raise ValueError("nothing to recite")
        audio = _hall(np.concatenate(pieces), self.s.tts_reverb)
        peak = float(np.max(np.abs(audio))) or 1.0
        audio = (audio / peak * 0.9).astype(np.float32)
        buf = io.BytesIO()
        sf.write(buf, audio, SAMPLE_RATE, format="WAV", subtype="PCM_16")
        wav_path.write_bytes(buf.getvalue())
        meta_path.write_text(json.dumps([s.__dict__ for s in segs]), "utf-8")
        return key, segs


class _TooLong(Exception):
    pass


def _hall(audio: np.ndarray, wet: float) -> np.ndarray:
    """A light hall echo: the recitation sounds like it is heard in a large room, not a booth."""
    if wet <= 0:
        return audio
    rng = np.random.default_rng(7)
    n = int(1.4 * SAMPLE_RATE)
    t = np.arange(n) / SAMPLE_RATE
    ir = rng.standard_normal(n) * np.exp(-t * 6.9 / 1.3)          # about 1.3 s to fade by 60 dB
    ir = np.convolve(ir, np.ones(6) / 6, mode="same")               # soften the highs a little
    ir[: int(0.025 * SAMPLE_RATE)] = 0                              # 25 ms before the first reflections
    ir /= np.sqrt(np.sum(ir ** 2))
    tail = fftconvolve(audio, ir)[: len(audio) + n]
    out = np.zeros(len(tail), np.float32)
    out[: len(audio)] += audio
    out += wet * tail.astype(np.float32)
    return out


_reciter: Reciter | None = None


def get_reciter() -> Reciter:
    global _reciter
    if _reciter is None:
        _reciter = Reciter()
    return _reciter
