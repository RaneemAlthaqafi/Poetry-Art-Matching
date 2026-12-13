"""Poem recitation with Gemini TTS (free tier of Google AI Studio, same key as the LLM).

Gemini's speech models take a director's note in plain language, so each poem gets one: a deep,
resonant voice reciting classical Arabic at a poetry evening, slow and measured, with the poem's own
emotion (the mood the LLM read in the poem). The poem goes in groups of verses, one request per
group, to stay well inside the free quota.

The model returns one stretch of audio per group with no timings. To highlight the hemistich being
recited, the pauses in the audio are found (the reciter breathes between the two halves of a verse and
longer between verses) and the longest ones become the boundaries; if too few pauses are found, the
voiced span is divided in proportion to the length of each hemistich.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import re
import time

import httpx
import numpy as np
import soundfile as sf

from ..config import get_settings
from .recitation import Segment

log = logging.getLogger(__name__)

SAMPLE_RATE = 24000                 # Gemini TTS returns 16-bit mono PCM at 24 kHz
VERSES_PER_REQUEST = 8
GROUP_PAUSE = 0.8                   # silence put between two groups, seconds
API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

PACE = {  # the page's speed control, in words the model follows
    "slow": "very slow and unhurried, letting every word and every pause breathe",
    "measured": "slow and measured, with the dignity of a classical recital",
    "brisk": "at a steady, flowing pace, still unhurried",
}


class TTSUnavailable(RuntimeError):
    """Gemini TTS can't be used now (no key, quota spent, service down): fall back to tiny-voca."""


def _pace(speed: float | None) -> str:
    if speed is None:
        return PACE["measured"]
    return PACE["slow"] if speed < 0.86 else PACE["brisk"] if speed > 1.0 else PACE["measured"]


def _words(x) -> list[str]:
    if not x:
        return []
    return [str(w) for w in (x if isinstance(x, (list, tuple)) else [x]) if w]


def direction(mood, emotions, speed: float | None, woman: bool = False) -> str:
    feeling = ", ".join(dict.fromkeys(_words(mood) + _words(emotions)))
    return (
        "Recite the following classical Arabic poem as a master reciter would at a poetry evening. "
        + ("Use a rich, warm, expressive and dignified female voice, graceful and pleasing to the ear. "
           if woman else "Use a deep, warm, resonant and majestic voice, rich and pleasing to the ear. ")
        + "Speak eloquent classical Arabic (fusha) with perfect pronunciation, full case endings and a "
        "clear, ringing rhyme at the end of each verse. Follow the rhythm of the meter. "
        f"Pace: {_pace(speed)}. "
        "Pause briefly between the two halves of each verse and pause longer between verses. "
        + (f"Let the voice carry the poem's feeling: {feeling}. " if feeling else "Let the voice carry the poem's feeling. ")
        + "Read only the poem, add nothing.\n\n"
    )


def _poem_lines(verses: list[list[str]]) -> str:
    return "\n".join("  ...  ".join(h.strip() for h in v if h.strip()) + " ." for v in verses)


_exhausted: dict[str, float] = {}   # model -> time its daily quota resets (free tier: 10 requests/day/model)


def _request(text: str, voice: str | None = None, max_seconds: float | None = None) -> np.ndarray:
    """One recitation from the first TTS model with quota left (each model has its own daily quota)."""
    s = get_settings()
    models = [m for m in dict.fromkeys([s.gemini_tts_model, *s.gemini_tts_fallback_models])
              if _exhausted.get(m, 0) < time.time()]
    if not models:
        raise TTSUnavailable("Gemini TTS daily quota spent on every model")
    last = ""
    for model in models:
        try:
            return _request_model(model, text, voice, max_seconds)
        except TTSUnavailable as e:
            last = str(e)
            log.warning("TTS model %s unavailable: %s", model, e)
    raise TTSUnavailable(last)


def _request_model(model: str, text: str, voice: str | None, max_seconds: float | None) -> np.ndarray:
    s = get_settings()
    body = {
        "contents": [{"parts": [{"text": text}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice or s.gemini_tts_voice}}},
        },
    }
    last = ""
    for attempt in range(3):
        try:
            r = httpx.post(API.format(model=model), json=body, timeout=180,
                           headers={"x-goog-api-key": s.llm_api_key})
        except httpx.HTTPError as e:
            last = str(e)
            time.sleep(3 * (attempt + 1))
            continue
        if r.status_code == 429:
            # per-minute limit: wait if the server says it is short; daily quota: skip this model until it resets
            m = re.search(r'"retryDelay":\s*"(\d+(?:\.\d+)?)s"', r.text)
            wait = float(m.group(1)) if m else 3600.0
            if wait <= 40 and attempt < 2:
                time.sleep(wait + 1)
                continue
            _exhausted[model] = time.time() + wait
            raise TTSUnavailable(f"quota reached, resets in {wait / 3600:.1f} h")
        if r.status_code in (500, 502, 503, 504):
            last = f"HTTP {r.status_code}"
            time.sleep(5 * (attempt + 1))
            continue
        if r.status_code != 200:
            raise TTSUnavailable(f"HTTP {r.status_code}: {r.text[:200]}")
        try:
            data = r.json()["candidates"][0]["content"]["parts"][0]["inlineData"]["data"]
        except (KeyError, IndexError, ValueError):
            last = "no audio in response"
            continue
        pcm = np.frombuffer(base64.b64decode(data), dtype="<i2").astype(np.float32) / 32768.0
        if len(pcm) < SAMPLE_RATE // 2:
            last = "audio too short"
            continue
        if max_seconds and len(pcm) / SAMPLE_RATE > max_seconds:
            # the model sometimes runs on (noise or repetition); such audio is not usable
            last = f"audio implausibly long ({len(pcm) / SAMPLE_RATE:.0f}s)"
            continue
        return pcm
    raise TTSUnavailable(last)


def _gaps(audio: np.ndarray, min_gap: float = 0.16) -> tuple[list[tuple[float, float]], float, float]:
    """Silent stretches inside the audio, as (start, end) seconds, plus where speech starts and ends."""
    frame = int(0.02 * SAMPLE_RATE)
    n = len(audio) // frame
    if n == 0:
        return [], 0.0, len(audio) / SAMPLE_RATE
    rms = np.sqrt(np.mean(audio[: n * frame].reshape(n, frame) ** 2, axis=1))
    loud = np.percentile(rms, 95)
    silent = rms < max(loud * 0.06, 1e-4)
    voiced = np.flatnonzero(~silent)
    if not len(voiced):
        return [], 0.0, len(audio) / SAMPLE_RATE
    first, last = voiced[0], voiced[-1]
    gaps, i = [], first
    while i <= last:
        if silent[i]:
            j = i
            while j <= last and silent[j]:
                j += 1
            if (j - i) * 0.02 >= min_gap:
                gaps.append((i * 0.02, j * 0.02))
            i = j
        else:
            i += 1
    return gaps, first * 0.02, (last + 1) * 0.02


def segment(audio: np.ndarray, pieces: list[str]) -> list[tuple[float, float]]:
    """Start and end (seconds) of each piece of text within audio."""
    gaps, t0, t1 = _gaps(audio)
    k = len(pieces) - 1
    if k == 0:
        return [(t0, t1)]
    lengths = np.array([max(len(p), 1) for p in pieces], dtype=float)
    if len(gaps) >= k:
        # choose k pauses, in order, that are long and near where the text says a break should fall
        # (dynamic programming over the pauses, so an early boundary never uses up a later one)
        expected = t0 + (t1 - t0) * np.cumsum(lengths)[:-1] / lengths.sum()
        avg = (t1 - t0) / len(pieces)
        n = len(gaps)
        score = np.array([[(g1 - g0) - 0.25 * abs((g0 + g1) / 2 - e) / avg for g0, g1 in gaps] for e in expected])
        best = np.full((k, n), -np.inf)
        back = np.zeros((k, n), dtype=int)
        best[0] = score[0]
        for j in range(1, k):
            run, arg = -np.inf, -1
            for i in range(j, n):
                if best[j - 1, i - 1] > run:
                    run, arg = best[j - 1, i - 1], i - 1
                best[j, i] = run + score[j, i]
                back[j, i] = arg
        i = int(np.argmax(best[k - 1]))
        picks = [i]
        for j in range(k - 1, 0, -1):
            i = int(back[j, i])
            picks.append(i)
        chosen = [gaps[i] for i in reversed(picks)]
        bounds = [t0] + [x for g in chosen for x in g] + [t1]
        return [(float(bounds[2 * i]), float(bounds[2 * i + 1])) for i in range(len(pieces))]
    # fallback: split the voiced span in proportion to text length
    edges = t0 + (t1 - t0) * np.concatenate([[0], np.cumsum(lengths) / lengths.sum()])
    return [(float(edges[i]), float(edges[i + 1])) for i in range(len(pieces))]


class GeminiReciter:
    def __init__(self):
        self.s = get_settings()

    @property
    def available(self) -> bool:
        return bool(self.s.llm_api_key) and "generativelanguage.googleapis.com" in self.s.llm_base_url

    def audio_path(self, key: str):
        return self.s.cache_dir / "audio" / f"{key}.wav"

    def recite(self, verses: list[list[str]], speed: float | None = None, mood=None, emotions=None,
               woman: bool = False) -> tuple[str, list[Segment]]:
        if not self.available:
            raise TTSUnavailable("no AI Studio key")
        note = direction(mood, emotions, speed, woman)
        voice = self.s.gemini_tts_voice_female if woman else self.s.gemini_tts_voice
        key = hashlib.sha256(json.dumps([verses, note, self.s.gemini_tts_model, voice],
                                        ensure_ascii=False).encode()).hexdigest()[:24]
        wav_path, meta_path = self.audio_path(key), self.audio_path(key).with_suffix(".json")
        if wav_path.exists() and meta_path.exists():
            return key, [Segment(**d) for d in json.loads(meta_path.read_text("utf-8"))]

        out, segs, t = [], [], 0.0
        for g in range(0, len(verses), VERSES_PER_REQUEST):
            group = verses[g: g + VERSES_PER_REQUEST]
            n_parts = sum(1 for v in group for h in v if h.strip())
            audio = _request(note + _poem_lines(group), voice, max_seconds=10 * n_parts + 8)
            pieces = [(g + vi, pi, h) for vi, v in enumerate(group) for pi, h in enumerate(v) if h.strip()]
            for (vi, pi, _), (a, b) in zip(pieces, segment(audio, [p[2] for p in pieces])):
                segs.append(Segment(vi, pi, round(t + a, 3), round(t + b, 3)))
            out.append(audio)
            t += len(audio) / SAMPLE_RATE
            if g + VERSES_PER_REQUEST < len(verses):
                out.append(np.zeros(int(GROUP_PAUSE * SAMPLE_RATE), dtype=np.float32))
                t += GROUP_PAUSE

        audio = np.concatenate(out)
        peak = float(np.max(np.abs(audio))) or 1.0
        audio = audio * (0.9 / peak)
        wav_path.parent.mkdir(parents=True, exist_ok=True)
        sf.write(wav_path, audio, SAMPLE_RATE, subtype="PCM_16")
        meta_path.write_text(json.dumps([s.__dict__ for s in segs]), "utf-8")
        log.info("Gemini TTS: %d verses, %.1fs of audio", len(verses), t)
        return key, segs


_gemini: GeminiReciter | None = None


def get_gemini_reciter() -> GeminiReciter:
    global _gemini
    if _gemini is None:
        _gemini = GeminiReciter()
    return _gemini
