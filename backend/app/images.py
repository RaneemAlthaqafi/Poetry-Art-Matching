"""Painting images served from our own origin: the source fetched once from the index's URL, and
resized WebP variants for the page, each made once and kept under data/cache/images."""
from __future__ import annotations

import io
import os
import re
import threading
from pathlib import Path

from .config import get_settings

WIDTHS = (480, 960, 1600)
SOURCE_MAX = 2000       # a few originals are 6,000+ px and tens of MB: kept no larger than this
WEBP_QUALITY = 75
BIG = 1_500_000         # bytes: a cached source above this is an uncapped original


class NotFound(Exception):
    pass


class FetchFailed(Exception):
    pass


_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def _lock(key: str) -> threading.Lock:
    """One maker per file: two visitors asking for the same new image wait for one fetch."""
    with _locks_guard:
        return _locks.setdefault(key, threading.Lock())


def _dir() -> Path:
    d = get_settings().cache_dir / "images"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _write(path: Path, data: bytes):
    tmp = path.with_suffix(path.suffix + f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def _painting(painting_id: str) -> dict:
    if not re.fullmatch(r"[\w-]{1,40}", painting_id):
        raise NotFound
    from .matching.engine import get_matcher
    idx = get_matcher().index
    i = idx.by_id.get(painting_id)
    if i is None or idx.hidden[i]:
        raise NotFound
    return idx.paintings[i]


def _fetch(url: str | None) -> bytes:
    import httpx
    if not url:
        raise FetchFailed
    try:
        r = httpx.get(url, follow_redirects=True, timeout=30,
                      headers={"User-Agent": get_settings().http_user_agent})
        r.raise_for_status()
    except httpx.HTTPError as e:
        raise FetchFailed from e
    return r.content


def _open(data: bytes, width: int):
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = 300_000_000      # museum scans are large, and come only from the index
    im = Image.open(io.BytesIO(data))
    im.draft("RGB", (width, width))            # JPEG: decode at a fraction of the size, much faster
    return im.convert("RGB")


def _shrink(data: bytes, limit: int, force: bool = False) -> bytes:
    """The bytes as they are when small enough, else a JPEG no wider or taller than `limit`."""
    from PIL import Image
    im = _open(data, limit)
    if not force and max(im.size) <= limit and data[:3] == b"\xff\xd8\xff":
        return data
    im.thumbnail((limit, limit), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    im.save(out, "JPEG", quality=88, optimize=True, progressive=True)
    return out.getvalue()


def source(painting_id: str) -> Path:
    """The painting's ~960 px JPEG (the index's `image`), for the gift video's canvas and the
    smaller variants."""
    path = _dir() / f"{painting_id}.jpg"
    if path.exists() and path.stat().st_size <= BIG:
        return path
    p = _painting(painting_id)
    with _lock(path.name):
        if not path.exists():
            _write(path, _shrink(_fetch(p.get("image")), SOURCE_MAX))
        elif path.stat().st_size > BIG:              # cached whole before sources were capped
            _write(path, _shrink(path.read_bytes(), SOURCE_MAX, force=True))
    return path


def variant(painting_id: str, width: int) -> Path:
    if width not in WIDTHS:
        raise NotFound
    path = _dir() / f"{painting_id}.w{width}.webp"
    if path.exists():
        return path
    p = _painting(painting_id)
    with _lock(path.name):
        if path.exists():
            return path
        data = None
        if width > 960 and p.get("image_large") and p.get("image_large") != p.get("image"):
            try:
                data = _fetch(p.get("image_large"))   # the 1920 px rendition, used once
            except FetchFailed:
                pass                                  # the smaller source still makes a picture
        if data is None:
            data = source(painting_id).read_bytes()
        from PIL import Image
        im = _open(data, width)
        if im.width > width:
            im = im.resize((width, max(1, round(im.height * width / im.width))), Image.Resampling.LANCZOS)
        out = io.BytesIO()
        im.save(out, "WEBP", quality=WEBP_QUALITY, method=4)
        _write(path, out.getvalue())
    return path


_warmer = None


def warm(painting_id: str, widths: tuple[int, ...]):
    """Make a painting's variants in the background, right after a match: by the time the page asks
    for them they are made, or being made (the page's request waits on the same lock)."""
    global _warmer
    if _warmer is None:
        from concurrent.futures import ThreadPoolExecutor
        _warmer = ThreadPoolExecutor(2, thread_name_prefix="image-warm")

    def run():
        for w in widths:
            try:
                variant(painting_id, w)
            except Exception:  # noqa: BLE001 - best effort; the page's own request reports errors
                return
    try:
        if not all((_dir() / f"{painting_id}.w{w}.webp").exists() for w in widths):
            _warmer.submit(run)
    except Exception:  # noqa: BLE001 - warming never fails a match
        pass
