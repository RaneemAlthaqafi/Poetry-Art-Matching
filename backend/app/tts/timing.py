"""Where each piece of text falls in a stretch of recited audio, found from the pauses in it."""
from __future__ import annotations

import numpy as np

SAMPLE_RATE = 24000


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


def segment(audio: np.ndarray, pieces: list[str], pauses: bool = True) -> list[tuple[float, float]]:
    """Start and end (seconds) of each piece of text within audio. `pauses`: whether one is made between them."""
    gaps, t0, t1 = _gaps(audio)
    k = len(pieces) - 1
    if k == 0:
        return [(t0, t1)]
    lengths = np.array([max(len(p), 1) for p in pieces], dtype=float)
    if pauses and len(gaps) >= k:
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
