"""Voices for letters: kept for a short time, encrypted, then deleted.

The browser encrypts the reader's recording (AES-GCM) before it is sent, and the key lives only in the
letter link's #fragment, which browsers never send to a server. So this module stores bytes it cannot
listen to, under an id nobody can guess, and deletes them after `voice_ttl_days`, or at once when the
sender asks with the delete token they were given (only its hash is kept). No name, no IP, nothing else
about the sender is stored.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import secrets
import threading
import time
from collections import defaultdict, deque
from pathlib import Path

from .config import get_settings

log = logging.getLogger("voices")
_ID = re.compile(r"[A-Za-z0-9_-]{22}")
_lock = threading.Lock()
_uploads: dict[str, deque] = defaultdict(deque)  # per client, only in memory, for the rate limit


class VoiceError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def _dir() -> Path:
    d = get_settings().data_dir / "voices"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _paths(vid: str) -> tuple[Path, Path]:
    d = _dir()
    return d / f"{vid}.bin", d / f"{vid}.json"


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _rate_ok(client: str) -> bool:
    s = get_settings()
    now = time.time()
    q = _uploads[client]
    while q and now - q[0] > 3600:
        q.popleft()
    if len(q) >= s.voice_uploads_per_hour:
        return False
    q.append(now)
    return True


def _used_bytes() -> int:
    return sum(p.stat().st_size for p in _dir().glob("*.bin"))


def save(data: bytes, client: str) -> dict:
    s = get_settings()
    if not s.voice_letters:
        raise VoiceError(403, "voice_off", "حفظ الأصوات متوقف في هذا الموقع")
    if not data or len(data) > s.voice_max_mb * 1024 * 1024:
        raise VoiceError(413, "too_large", f"التسجيل أكبر من {s.voice_max_mb} ميغابايت")
    if not _rate_ok(client):
        raise VoiceError(429, "too_many", "أرسلت تسجيلات كثيرة في ساعة واحدة، حاول بعد قليل")
    with _lock:
        if _used_bytes() + len(data) > s.voice_store_mb * 1024 * 1024:
            raise VoiceError(507, "store_full", "مساحة حفظ الأصوات ممتلئة الآن، أرسل صوتك ملفاً مع الرابط")
        vid = secrets.token_urlsafe(16)  # 22 characters, 128 bits
        token = secrets.token_urlsafe(24)
        expires = int(time.time() + s.voice_ttl_days * 86400)
        blob, meta = _paths(vid)
        blob.write_bytes(data)
        meta.write_text(json.dumps({"expires": expires, "delete": _hash(token)}), "utf-8")
    return {"id": vid, "delete_token": token, "expires": expires}


def _meta(vid: str) -> dict | None:
    if not _ID.fullmatch(vid):
        return None
    blob, meta = _paths(vid)
    if not blob.exists() or not meta.exists():
        return None
    m = json.loads(meta.read_text("utf-8"))
    if m["expires"] < time.time():
        _remove(vid)
        return None
    return m


def path_for(vid: str) -> tuple[Path, int] | None:
    m = _meta(vid)
    return (_paths(vid)[0], m["expires"]) if m else None


def delete(vid: str, token: str) -> bool:
    m = _meta(vid)
    if not m or not hmac.compare_digest(m["delete"], _hash(token or "")):
        return False
    _remove(vid)
    return True


def _remove(vid: str):
    for p in _paths(vid):
        p.unlink(missing_ok=True)


def sweep() -> int:
    """Delete every voice whose time is up. Runs at start-up and then every hour."""
    n = 0
    now = time.time()
    for meta in _dir().glob("*.json"):
        try:
            if json.loads(meta.read_text("utf-8"))["expires"] < now:
                _remove(meta.stem)
                n += 1
        except (OSError, ValueError, KeyError):
            _remove(meta.stem)
            n += 1
    for blob in _dir().glob("*.bin"):  # a blob without its metadata is never served: remove it
        if not blob.with_suffix(".json").exists():
            blob.unlink(missing_ok=True)
    if n:
        log.info("deleted %d expired voices", n)
    return n


def start_sweeper():
    def loop():
        while True:
            try:
                sweep()
            except Exception as e:  # noqa: BLE001 - the sweeper must keep running
                log.warning("voice sweep failed: %s", e)
            time.sleep(3600)

    threading.Thread(target=loop, daemon=True, name="voice-sweeper").start()
