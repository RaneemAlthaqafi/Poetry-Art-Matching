"""The surprise poems prepared ahead (matching/ready.py), without the model: the encoder is a stub."""
import os
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import Settings  # noqa: E402
from app.matching import embedder, ready  # noqa: E402


@pytest.fixture
def cache(tmp_path, monkeypatch):
    s = Settings(data_dir=tmp_path, llm_api_key="")
    monkeypatch.setattr(ready, "get_settings", lambda: s)
    monkeypatch.setattr(embedder, "get_settings", lambda: s)
    embedder._embed_query.cache_clear()
    yield s.cache_dir
    embedder._embed_query.cache_clear()


def _add(cache, ids):
    (cache / "ready").mkdir(parents=True, exist_ok=True)
    for i in ids:
        f = cache / "ready" / str(i)
        f.touch()
        os.utime(f, (0, 0))


def test_too_few_ready_leaves_it_to_the_library(cache):
    assert ready.pick() is None
    _add(cache, range(ready.AT_LEAST - 1))
    assert ready.pick() is None


def test_a_poem_does_not_come_back_soon(cache):
    _add(cache, range(1, 31))
    given = [ready.pick() for _ in range(20)]
    assert len(set(given)) == 20 and ready._wanted.is_set()


def test_kept_embedding_serves_the_next_process(cache, monkeypatch):
    calls = []

    def encode(texts):
        calls.append(texts)
        return [np.arange(4, dtype=np.float32)]
    monkeypatch.setattr(embedder, "_encode", encode)
    embedder.keep("قصيدة", raw_poem=True)
    embedder._embed_query.cache_clear()                       # another worker: nothing in memory
    assert embedder.embed_query("قصيدة", raw_poem=True).tolist() == [0, 1, 2, 3] and len(calls) == 1
    embedder.embed_query("كلمات زائر", raw_poem=True)          # a visitor's own words leave no file
    assert len(calls) == 2 and len(list((cache / "embeds").iterdir())) == 1
    next((cache / "embeds").iterdir()).write_bytes(b"")        # damaged: embedded again, no error
    embedder._embed_query.cache_clear()
    assert embedder.embed_query("قصيدة", raw_poem=True).tolist() == [0, 1, 2, 3]
