"""Private letters behind short links: kept as bytes this server cannot read.

The browser makes a short secret, and from it (PBKDF2) both the letter's id and its key. The letter is
encrypted there (AES-GCM) and only the ciphertext and the id come here; the secret stays in the link's
#fragment, which browsers never send. A letter does not expire: whoever keeps the link can open it again.
While it is being written its sender may replace or remove it with a token (only its hash is kept).
"""
from __future__ import annotations

import hashlib
import hmac
import re
import sqlite3
import time
from collections import defaultdict, deque
from contextlib import contextmanager

from .config import get_settings

MAX_BYTES = 16 * 1024                 # a full letter (24 verses, compressed) is about 3 KB
STORE_BYTES = 2 * 1024 ** 3           # past this nothing new is kept and the page falls back to the long link
NEW_PER_HOUR = 120                    # per visitor and worker
_ID = re.compile(r"[A-Za-z0-9_-]{22}")
_SCHEMA = """
CREATE TABLE IF NOT EXISTS letters(id TEXT PRIMARY KEY, body BLOB NOT NULL, token TEXT NOT NULL, day INTEGER NOT NULL);
"""
_new: dict[str, deque] = defaultdict(deque)   # per client, only in memory, for the rate limit


class LetterError(Exception):
    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status, self.code = status, code


@contextmanager
def _db():
    d = get_settings().data_dir / "letters"
    d.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(d / "letters.db", timeout=10)
    try:
        con.execute("PRAGMA journal_mode=WAL")
        con.execute(_SCHEMA)
        yield con
        con.commit()
    finally:
        con.close()


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _rate_ok(client: str) -> bool:
    now, q = time.time(), _new[client]
    while q and now - q[0] > 3600:
        q.popleft()
    if len(q) >= NEW_PER_HOUR:
        return False
    q.append(now)
    return True


def _used_bytes(con: sqlite3.Connection) -> int:
    return con.execute("PRAGMA page_count").fetchone()[0] * con.execute("PRAGMA page_size").fetchone()[0]


def save(lid: str, body: bytes, token: str, client: str):
    """Keep a letter, or replace one whose token the sender still holds."""
    if not _ID.fullmatch(lid) or len(token) < 20:
        raise LetterError(422, "bad_letter")
    if not body or len(body) > MAX_BYTES:
        raise LetterError(413, "too_large")
    with _db() as con:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT token FROM letters WHERE id=?", (lid,)).fetchone()
        if row:
            if not hmac.compare_digest(row[0], _hash(token)):
                raise LetterError(409, "taken")
            con.execute("UPDATE letters SET body=? WHERE id=?", (body, lid))
            return
        if not _rate_ok(client):
            raise LetterError(429, "too_many")
        if _used_bytes(con) > STORE_BYTES:
            raise LetterError(507, "store_full")
        con.execute("INSERT INTO letters VALUES(?,?,?,?)", (lid, body, _hash(token), int(time.time() // 86400)))


def read(lid: str) -> bytes | None:
    if not _ID.fullmatch(lid):
        return None
    with _db() as con:
        row = con.execute("SELECT body FROM letters WHERE id=?", (lid,)).fetchone()
    return row[0] if row else None


def delete(lid: str, token: str) -> bool:
    if not _ID.fullmatch(lid):
        return False
    with _db() as con:
        return con.execute("DELETE FROM letters WHERE id=? AND token=?", (lid, _hash(token or ""))).rowcount > 0
