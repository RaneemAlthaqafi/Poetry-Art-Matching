"""«فاجئني بقصيدة»: poems whose painting has already been worked out.

A poem nobody asked for before takes 10 to 15 seconds to match on the server's CPU (two embeddings and
a reading), against about one for a poem matched earlier. The visitor did not choose which poem comes,
so it may as well be one that is ready: a background thread prepares a few dozen, and one more each
time one is given out, so the choice keeps growing. Nothing here is needed for the site to work: with
no poem ready, a random one is taken from the library as before.

On disk, under the cache: ready/<poem id> (an empty file; its time is when the poem was last given
out, so the ones not seen for longest go first) and the poem's embeddings (embedder.keep). Shared by
the worker processes and kept across restarts.
"""
from __future__ import annotations

import logging
import os
import random
import threading
import time
from collections.abc import Callable
from pathlib import Path

from ..config import get_settings
from . import embedder
from .prompts import reading_to_text
from .readings import poem_reading

log = logging.getLogger(__name__)

ENOUGH = 40        # prepared after a first start, one at a time with a pause between them
AT_LEAST = 8       # fewer than this would repeat too soon: the library answers instead
AT_MOST = 1000     # then the same thousand go round
PAUSE = 15.0       # seconds between two at the start, so visitors keep the CPU

_wanted = threading.Event()
_started = threading.Lock()


def _dir() -> Path:
    d = get_settings().cache_dir / "ready"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _all() -> list[Path]:
    return [f for f in _dir().iterdir() if f.name.isdigit()]


def pick() -> int | None:
    """A prepared poem's id, from the third given out longest ago; None when too few are ready."""
    try:
        files = sorted(_all(), key=lambda f: f.stat().st_mtime)
        if len(files) < AT_LEAST:
            return None
        f = random.choice(files[: len(files) // 3])
        os.utime(f)
    except OSError as e:
        log.warning("ready poems: %s", e)
        return None
    _wanted.set()
    return int(f.name)


def prepare(poem_id: int, text: str) -> None:
    """Do for this poem everything a match does, and keep what was slow."""
    from .. import images
    from .engine import get_matcher
    s = get_settings()
    embedder.keep(text, raw_poem=True)
    if s.llm_enabled and s.use_poem_reading:
        try:
            embedder.keep(reading_to_text(poem_reading(text, fail_fast=True)))
        except Exception as e:  # noqa: BLE001 - the poem alone still finds its painting
            log.info("ready poem %s without a reading: %s", poem_id, e)
    result = get_matcher().match(text)
    images.warm(result["painting"]["id"], (960, 1600, 480))
    f = _dir() / str(poem_id)
    f.touch()
    os.utime(f, (0, 0))      # never given out: first in line


def start(new_poem: Callable[[], tuple[int, str] | None]) -> None:
    """Prepare poems in the background, once per process. `new_poem` gives an id and the text a match
    of it would see, or None when the poem it drew has no painting to show."""
    if not _started.acquire(blocking=False):
        return

    def run():
        while True:
            try:
                n = len(_all())
                if n >= ENOUGH:
                    _wanted.wait()
                    _wanted.clear()
                    if n >= AT_MOST:
                        continue
                got = new_poem()
                if got and not (_dir() / str(got[0])).exists():
                    prepare(*got)
            except Exception as e:  # noqa: BLE001 - a convenience: it must never take the site down
                log.warning("ready poems: %s", e)
                time.sleep(20 * PAUSE)
            time.sleep(PAUSE)

    threading.Thread(target=run, name="ready-poems", daemon=True).start()
