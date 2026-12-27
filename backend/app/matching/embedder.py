"""Multilingual text embeddings (default Qwen/Qwen3-Embedding-0.6B: Apache-2.0, Arabic, CPU-friendly)."""
from __future__ import annotations

import hashlib
import logging
import os
import queue
import threading
from concurrent.futures import Future
from functools import lru_cache
from pathlib import Path

import numpy as np

from ..config import get_settings

log = logging.getLogger(__name__)

# Qwen3-Embedding is instruction-aware: queries get a task line, documents do not.
TASK_READING = ("Given the imagined painting for an Arabic poem (scene, mood, emotions, themes, symbols), "
                "retrieve the real painting whose description matches it best")
TASK_RAW_POEM = ("Given an Arabic poem, retrieve the painting, described in Arabic verse and prose, that "
                 "shares its imagery, mood, emotions and themes")
TASK_MOTIF = "Given an Arabic poem, retrieve the Arabic poetic motif it expresses"

_model = None
_lock = threading.Lock()
_queue: queue.SimpleQueue = queue.SimpleQueue()
_workers: list[threading.Thread] = []
MAX_BATCH = 8


def _work():
    while True:
        items = [_queue.get()]
        while len(items) < MAX_BATCH:              # whatever else is waiting goes in the same batch
            try:
                items.append(_queue.get_nowait())
            except queue.Empty:
                break
        try:
            vecs = model().encode([t for t, _ in items], batch_size=len(items), normalize_embeddings=True)
            for (_, f), v in zip(items, vecs):
                f.set_result(v)
        except BaseException as e:  # noqa: BLE001 - handed to the waiting requests
            for _, f in items:
                if not f.done():
                    f.set_exception(e)


def _encode(texts: list[str]):
    """Live encodes run on EMBED_CONCURRENCY encoder threads per process (default 2), and texts
    that arrive together are encoded as one batch. Under a burst of visitors the requests queue
    here instead of each allocating its own activations at once (16 at once took the API to 6.5 GB),
    and a batch uses the CPU better than many single encodes fighting for the same cores."""
    if not _workers:
        model()                                    # loads under _lock, so before taking it here
        with _lock:
            if not _workers:
                for i in range(max(1, get_settings().embed_concurrency)):
                    t = threading.Thread(target=_work, name=f"embed-{i}", daemon=True)
                    t.start()
                    _workers.append(t)
    futs = []
    for t in texts:
        f: Future = Future()
        _queue.put((t, f))
        futs.append(f)
    return [f.result() for f in futs]


def model():
    global _model
    with _lock:
        if _model is None:
            import torch
            from sentence_transformers import SentenceTransformer
            name = get_settings().embed_model
            log.info("loading embedding model %s", name)
            # float32: the checkpoint is bfloat16, which is ~6x slower on CPUs without native bf16
            _model = SentenceTransformer(name, device="cpu", model_kwargs={"torch_dtype": torch.float32})
    return _model


def _query_text(text: str, task: str) -> str:
    if "qwen3-embedding" in get_settings().embed_model.lower():
        return f"Instruct: {task}\nQuery: {text}"
    if "e5" in get_settings().embed_model.lower():
        return f"query: {text}"
    return text


def embed_documents(texts: list[str], batch_size: int = 16) -> np.ndarray:
    v = model().encode(texts, batch_size=batch_size, normalize_embeddings=True, show_progress_bar=True)
    return np.asarray(v, dtype=np.float32)


_motif_cache: dict[str, np.ndarray] = {}


def embed_motifs(motifs: list[str]) -> np.ndarray:
    """Short motif labels, embedded once and kept: the same few dozen recur across paintings."""
    todo = [m for m in motifs if m not in _motif_cache]
    if todo:
        for m, v in zip(todo, _encode(todo)):
            _motif_cache[m] = np.asarray(v, dtype=np.float32)
    return np.stack([_motif_cache[m] for m in motifs])


# The opening verses carry a poem's imagery, and attention cost grows with the square of the length:
# on CPU 300 characters take ~1 s, 1,200 take ~9 s; an 80-verse ode in full took 17 s.
POEM_CHARS = 500


def _head(text: str, limit: int = POEM_CHARS) -> str:
    if len(text) <= limit:
        return text
    cut = text.rfind("\n", 0, limit)
    return text[: cut if cut > limit // 2 else limit]


def embed_query(text: str, raw_poem: bool = False) -> np.ndarray:
    return _embed_query(_head(text) if raw_poem else text, raw_poem).copy()


@lru_cache(maxsize=512)   # a poem is embedded once per match, and again when it is matched anew
def _embed_query(text: str, raw_poem: bool) -> np.ndarray:
    q = _query_text(text, TASK_RAW_POEM if raw_poem else TASK_READING)
    f = _kept(q)
    if f.exists():
        try:
            return np.load(f)
        except (OSError, ValueError, EOFError):   # a damaged file: embed it again
            pass
    return np.asarray(_encode([q])[0], dtype=np.float32)


def _kept(q: str) -> Path:
    s = get_settings()
    return s.cache_dir / "embeds" / (hashlib.sha256(f"{s.embed_model}|{q}".encode()).hexdigest()[:24] + ".npy")


def keep(text: str, raw_poem: bool = False) -> None:
    """Embed a text and keep its vector on disk (4 KB), for every worker and after a restart. Only for
    library poems prepared ahead (ready.py): what a visitor writes is never kept here."""
    v = embed_query(text, raw_poem)
    f = _kept(_query_text(_head(text) if raw_poem else text, TASK_RAW_POEM if raw_poem else TASK_READING))
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f"{f.stem}.{os.getpid()}-{threading.get_ident()}.tmp")
        with tmp.open("wb") as out:
            np.save(out, v)
        tmp.replace(f)
