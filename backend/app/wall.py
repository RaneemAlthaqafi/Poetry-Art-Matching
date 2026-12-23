"""The public dedications: what people chose to hang where everyone can read it.

A private letter lives inside its own link and never reaches this module. A dedication comes here only
when its sender switches publishing on, and then it is public in full: the names, the words, and the
voice if one is sent. So unlike app/voices.py nothing here is encrypted, and the page says so.

Kept in one SQLite file (data/wall/wall.db, in its own docker volume) with the voices beside it:
  dedications  the text; `id` orders them (newest first, the cursor of the list), `pid` is the public id
  words        each word of the recipient's normalised name -> dedication, for the plain search (?q=)
  reports      one row per reader who reported one (a salted hash of the address, not the address)
  hits         publish/report times per salted address hash, for the rate limits (shared by all workers)

To whom: a first name alone (one word, so no full name of a person is ever hung in public), or a
handle on one of a few social networks. The handle is only a key kept and searched here; no network
is ever asked about it. `to_kind`, `to_platform` and `to_key` (the normalised name or handle) carry
that, and the search by name or by handle reads them.

The sender gets a delete token (only its hash is kept) and can remove the dedication at any time.
A voice is deleted after `voice_ttl_days`; the words stay until their sender removes them.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from . import moderation
from .config import get_settings
from .poetry.arabic import clean, normalize
from .poetry.reverence import mentions_prophet

log = logging.getLogger("wall")

TO_MAX, MESSAGE_MAX, VERSES_MAX, HEMISTICH_MAX, TITLE_MAX = 40, 280, 24, 300, 120
NAME_MAX = 24                                    # letters of a first name (a compound one included)
PAGE = 18
VISIBLE = "status IN ('live','approved')"
_PID = re.compile(r"[A-Za-z0-9_-]{11}")
_NAME = re.compile(r"@?[A-Za-z0-9\u0621-\u0652 .'_-]+")
_LETTER = re.compile(r"[A-Za-z\u0621-\u064A]")
_FIRST_NAME = re.compile(r"[A-Za-z\u0621-\u064A\u064B-\u0652\u0670 ]+")     # letters and their harakat, nothing else
# The first names that are written as two words. Anything else in two words is a full name, and refused.
_ABD = {"عبد", "abd", "abdul", "abdel"}                                    # عبد الله، عبد الرحمن، Abdul Rahman
_KUNYA = {"ابو", "ابا", "ابي", "ام", "abu", "abou", "um", "umm", "om"}                         # أبو فهد، أم خالد
_SECOND = {"الله", "الدين", "الهدي", "الاسلام", "الرحمن"}                   # نور الدين، ضيف الله، نور الهدى (normalised)

# where a handle may live: its letters, its length, and the addresses a pasted profile link comes from
PLATFORMS: dict[str, dict] = {
    "snapchat": {"re": re.compile(r"[a-z][a-z0-9._-]{1,13}[a-z0-9]"), "hosts": ("snapchat.com",)},
    "x": {"re": re.compile(r"[a-z0-9_]{1,15}"), "hosts": ("x.com", "twitter.com")},
    "tiktok": {"re": re.compile(r"[a-z0-9._]{1,23}[a-z0-9_]"), "hosts": ("tiktok.com",)},
    "instagram": {"re": re.compile(r"(?!.*\.\.)[a-z0-9_](?:[a-z0-9._]{0,28}[a-z0-9_])?"), "hosts": ("instagram.com",)},
    "telegram": {"re": re.compile(r"[a-z][a-z0-9_]{4,31}"), "hosts": ("t.me", "telegram.me")},
}
_URL_HEAD = re.compile(r"^(?:https?://)?(?:www\.|m\.|mobile\.)?([a-z0-9-]+(?:\.[a-z0-9-]+)+)/", re.I)
_SPACES = re.compile(r"\s+")
_NAME_OF_MANY = re.compile(r"(?:^| )[وفبكل]{0,2}محمد[اً]?(?= |$)")   # in a message, most often the friend's own name
# what a browser's recorder produces: WebM/Opus (Chrome, Firefox), MP4/AAC (Safari), Ogg (older Firefox)
_VOICE_TYPES = {"audio/webm": "webm", "audio/mp4": "mp4", "audio/ogg": "ogg"}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS dedications(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  pid TEXT NOT NULL UNIQUE,
  created INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'live',          -- live | approved (reviewed, reports no longer hide it) | hidden
  to_name TEXT NOT NULL,                        -- as shown: the first name, or the handle without its @
  to_kind TEXT NOT NULL DEFAULT 'name',         -- name | handle
  to_platform TEXT NOT NULL DEFAULT '',         -- for a handle: one of PLATFORMS
  to_key TEXT NOT NULL DEFAULT '',              -- what search compares: the normalised name, or the handle
  from_name TEXT NOT NULL DEFAULT '',
  message TEXT NOT NULL DEFAULT '',
  kind TEXT NOT NULL,                           -- poem (a poem's verses) | own (the sender's own words)
  title TEXT NOT NULL DEFAULT '',
  poet TEXT NOT NULL DEFAULT '',
  verses TEXT NOT NULL,                         -- JSON [[hemistich, hemistich] | [line]]
  poem_id INTEGER,
  painting TEXT,
  seal TEXT NOT NULL DEFAULT '',
  recite INTEGER NOT NULL DEFAULT 1,
  voice_type TEXT,
  voice_marks TEXT,
  voice_expires INTEGER,
  delete_hash TEXT NOT NULL,
  reports INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS dedications_status ON dedications(status, id);
CREATE TABLE IF NOT EXISTS words(word TEXT NOT NULL, ded INTEGER NOT NULL, PRIMARY KEY(word, ded)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS words_ded ON words(ded);
CREATE TABLE IF NOT EXISTS reports(ded INTEGER NOT NULL, who TEXT NOT NULL, created INTEGER NOT NULL,
                                   PRIMARY KEY(ded, who)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS hits(kind TEXT NOT NULL, who TEXT NOT NULL, ts INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS hits_who ON hits(kind, who, ts);
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT NOT NULL);
"""
_ready: set[str] = set()
_init_lock = threading.Lock()


class WallError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


# -- storage ------------------------------------------------------------------------------------
def _dir() -> Path:
    d = get_settings().data_dir / "wall"
    (d / "voices").mkdir(parents=True, exist_ok=True)
    return d


def _voice_path(pid: str) -> Path:
    return _dir() / "voices" / f"{pid}.bin"


@contextmanager
def _db():
    path = _dir() / "wall.db"
    con = sqlite3.connect(path, timeout=10)
    con.row_factory = sqlite3.Row
    try:
        key = str(path)
        if key not in _ready:
            with _init_lock:
                con.execute("PRAGMA journal_mode=WAL")
                con.executescript(_SCHEMA)
                con.execute("INSERT OR IGNORE INTO meta VALUES('salt', ?)", (secrets.token_hex(16),))
                con.commit()
                _migrate(con)
                _ready.add(key)
        con.execute("PRAGMA synchronous=NORMAL")
        yield con
        con.commit()
    finally:
        con.close()


def _migrate(con: sqlite3.Connection):
    """A file made before recipients had a kind: add the columns and give every row its key. Nothing
    is rewritten or dropped; an old recipient stays as it was written, found by its first name.
    Safe to run again, and by several workers at once (one of them does it, under the write lock)."""
    con.execute("BEGIN IMMEDIATE")
    try:
        have = {r[1] for r in con.execute("PRAGMA table_info(dedications)")}
        for col, ddl in (("to_kind", "TEXT NOT NULL DEFAULT 'name'"), ("to_platform", "TEXT NOT NULL DEFAULT ''"),
                         ("to_key", "TEXT NOT NULL DEFAULT ''")):
            if col not in have:
                con.execute(f"ALTER TABLE dedications ADD COLUMN {col} {ddl}")
        con.execute("CREATE INDEX IF NOT EXISTS dedications_to ON dedications(to_kind, to_platform, to_key, id)")
        for r in con.execute("SELECT id, to_name FROM dedications WHERE to_key=''").fetchall():
            con.execute("UPDATE dedications SET to_key=? WHERE id=?", (_old_key(r["to_name"]), r["id"]))
        con.commit()
    except BaseException:
        con.rollback()
        raise


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _who(con: sqlite3.Connection, client: str) -> str:
    """The visitor's address as a salted hash: enough to count, useless to anyone who reads the file."""
    salt = con.execute("SELECT v FROM meta WHERE k='salt'").fetchone()[0]
    return hashlib.sha256(f"{salt}:{client}".encode()).hexdigest()[:24]


def _allow(con: sqlite3.Connection, kind: str, who: str, limits: list[tuple[int, int]]) -> bool:
    """`limits`: (seconds, most allowed in them). Records the hit when it is allowed."""
    now = int(time.time())
    for window, most in limits:
        n = con.execute("SELECT count(*) FROM hits WHERE kind=? AND who=? AND ts>?", (kind, who, now - window)).fetchone()[0]
        if n >= most:
            return False
    con.execute("INSERT INTO hits VALUES(?,?,?)", (kind, who, now))
    return True


# -- what a dedication may say ------------------------------------------------------------------
def _line(text: str | None, limit: int) -> str:
    return _SPACES.sub(" ", clean(text or "")).strip()[:limit]


def _name(text: str | None, field: str, required: bool) -> str:
    name = _line(text, 200)
    label = "اسم من تهديه" if field == "to" else "اسمك"
    if not name:
        if required:
            raise WallError(422, "no_recipient", "اكتب اسم من تهديه ليُعلَّق الإهداء باسمه")
        return ""
    if len(name) > TO_MAX:
        raise WallError(422, "name_long", f"{label} أطول من {TO_MAX} حرفاً")
    if not _NAME.fullmatch(name) or len(_LETTER.findall(name)) < 2:
        raise WallError(422, "bad_name", f"{label}: حروف وأرقام فقط، حرفان على الأقل (ويصح معرِّف مثل ‎@name)")
    return name


def _compound(first: str, second: str) -> bool:
    """Two normalised words that are one first name: عبد الله، نور الدين، Abdul Rahman."""
    if first in _ABD:
        return len(second) >= 3 and (second.startswith("ال") or second.isascii())
    if first in _KUNYA:
        return len(second) >= 2
    return second in _SECOND and len(first) >= 2


def _old_key(name: str) -> str:
    """The key of a recipient written before the one-word rule: its first name."""
    words = _tokens(name)
    if len(words) > 1 and _compound(words[0], words[1]):
        return words[0] + words[1]
    return words[0] if words else ""


def first_name(text: str | None, partial: bool = False) -> tuple[str, str]:
    """(the name as shown, its key). One word; two only for a compound first name. `partial`: a
    search as it is typed, so its length is not judged and it may be empty."""
    name = _line(text, 200)
    if not name:
        if partial:
            return "", ""
        raise WallError(422, "no_recipient", "اكتب اسم من تهديه ليُعلَّق الإهداء باسمه")
    if not _FIRST_NAME.fullmatch(name):
        raise WallError(422, "bad_name", "الاسم حروفٌ فقط، بلا أرقام ولا رموز")
    words = _tokens(name)
    if len(words) > 2 or (len(words) == 2 and not _compound(*words)):
        raise WallError(422, "full_name", "اكتب الاسم الأول وحده؛ لا يُنشر اسمٌ كامل حفظاً لخصوصية صاحبه")
    key = "".join(words)
    if len(key) > NAME_MAX:
        raise WallError(422, "name_long", f"الاسم أطول من {NAME_MAX} حرفاً")
    if len(key) < 2 and not partial:
        raise WallError(422, "bad_name", "اكتب الاسم الأول لمن تهديه، حرفين على الأقل")
    return name, key


def handle(text: str | None, platform: str | None, partial: bool = False) -> tuple[str, str]:
    """(platform, handle): lowercased, without its @, out of a pasted profile link when one is given.
    Never looked up anywhere: it is only the key a dedication is kept and found under."""
    if platform not in PLATFORMS:
        raise WallError(422, "no_platform", "اختر المنصَّة أولاً")
    h = _SPACES.sub("", clean(text or ""))[:200].lower()
    link = _URL_HEAD.match(h)
    if link:                                          # x.com/name, tiktok.com/@name, snapchat.com/add/name?x=1
        host = link.group(1)
        if not any(host == d or host.endswith("." + d) for d in PLATFORMS[platform]["hosts"]):
            raise WallError(422, "bad_handle", "هذا الرابط ليس من المنصَّة المختارة. اكتب المعرِّف وحده")
        parts = [x for x in re.split(r"[?#]", h[link.end():])[0].split("/") if x and x != "add"]
        h = parts[0] if parts else ""
    h = h.lstrip("@")
    if not h:
        if partial:
            return platform, ""
        raise WallError(422, "no_recipient", "اكتب معرِّف من تهديه ليُعلَّق الإهداء به")
    ok = re.fullmatch(r"[a-z0-9._-]{1,32}", h) if partial else PLATFORMS[platform]["re"].fullmatch(h)
    if not ok or (not partial and h.isdigit() and len(h) >= 7):          # a phone number is not a handle
        raise WallError(422, "bad_handle", "معرِّف غير صحيح على هذه المنصَّة: حروف لاتينية وأرقام، بلا مسافات ولا روابط")
    return platform, h


def _check_public(*texts: str):
    """Nothing that reaches a person outside the page, and no abuse."""
    for t in texts:
        found = moderation.contact(t)
        if found:
            what = {"link": "روابط", "email": "عناوين بريد", "phone": "أرقام هواتف"}[found]
            raise WallError(422, "contact", f"الإهداءات العامة لا تحمل {what}. احذفها ثم انشر.")
        if moderation.abusive(t):
            raise WallError(422, "abusive", "في النص ألفاظ لا تُنشر في الإهداءات العامة. عدِّله ثم انشر.")


def _verses(raw) -> list[list[str]]:
    out = []
    for v in (raw or [])[:VERSES_MAX]:
        parts = [_line(h, HEMISTICH_MAX) for h in (v if isinstance(v, list) else [v])[:2]]
        parts = [h for h in parts if h]
        if parts:
            out.append(parts)
    return out


def publish(body: dict, client: str, *, poem: dict | None = None, painting_ok=lambda _id: False) -> dict:
    """Validate and store one dedication. `poem`: the library poem when the verses come from it (then
    the text is the library's, not the sender's). Returns the public view and the delete token."""
    s = get_settings()
    if not s.wall:
        raise WallError(403, "wall_off", "الإهداءات العامة متوقفة الآن")
    if body.get("to_kind") == "handle":
        to_kind = "handle"
        platform, to = handle(body.get("to"), body.get("to_platform"))
        to_key, named = to, " ".join(_tokens(to))     # a handle is not a link; its words still may not be abuse
    else:
        to_kind, platform = "name", ""
        to, to_key = first_name(body.get("to"))
        named = to
    sender = _name(body.get("from"), "from", False)
    message = "\n".join(_line(ln, MESSAGE_MAX) for ln in str(body.get("message") or "").splitlines() if ln.strip())[:MESSAGE_MAX]
    seal = [*str(body.get("seal") or "").strip()][:1]
    if poem:
        kind, title, poet = "poem", poem["title"], poem["poet"]
        ids = [i for i in (body.get("verse_ids") or range(len(poem["verses"]))) if isinstance(i, int) and 0 <= i < len(poem["verses"])]
        verses = _verses([poem["verses"][i] for i in ids[:VERSES_MAX]])
        _check_public(named, sender, message)
    else:
        kind = "own" if body.get("kind") == "own" else "poem"
        title, poet = _line(body.get("title"), TITLE_MAX), _line(body.get("poet"), TITLE_MAX)
        verses = _verses(body.get("verses"))
        _check_public(named, sender, message, title, poet, "\n".join(" ".join(v) for v in verses))
    if not verses and not message:
        raise WallError(422, "empty", "اكتب أبياتاً أو كلمة إهداء لتُنشر")

    painting = body.get("painting")
    if not (isinstance(painting, str) and re.fullmatch(r"[\w-]{1,40}", painting) and painting_ok(painting)):
        painting = None
    # the reverence rule of the match itself: no painting beside words that mention the Prophet
    poem_text = "\n".join(" ".join(v) for v in verses)
    if painting and (mentions_prophet(poem_text, title=title) or mentions_prophet(_NAME_OF_MANY.sub(" ", normalize(message)))):
        painting = None

    marks = [round(float(m), 2) for m in (body.get("voice_marks") or [])[:60] if isinstance(m, (int, float)) and m >= 0]
    pid, token, now = secrets.token_urlsafe(8), secrets.token_urlsafe(24), int(time.time())
    with _db() as con:
        who = _who(con, client)
        if con.execute("SELECT count(*) FROM dedications WHERE created>?", (now - 86400,)).fetchone()[0] >= s.wall_daily_cap:
            raise WallError(429, "wall_full", "عُلِّق اليوم ما يكفي من الإهداءات، عُد غداً")
        if not _allow(con, "publish", who, [(3600, s.wall_posts_per_hour), (86400, s.wall_posts_per_day)]):
            raise WallError(429, "too_many", "نشرت إهداءات كثيرة في وقت قصير، حاول لاحقاً")
        cur = con.execute(
            "INSERT INTO dedications(pid, created, to_name, to_kind, to_platform, to_key, from_name, message, kind, title, poet,"
            " verses, poem_id, painting, seal, recite, voice_marks, delete_hash) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (pid, now, to, to_kind, platform, to_key, sender, message, kind, title, poet, json.dumps(verses, ensure_ascii=False),
             poem["id"] if poem else None, painting, seal[0] if seal else "", 0 if body.get("recite") is False else 1,
             json.dumps(marks), _hash(token)))
        con.executemany("INSERT OR IGNORE INTO words VALUES(?,?)", [(w, cur.lastrowid) for w in {*_tokens(to), to_key}])
        row = con.execute("SELECT * FROM dedications WHERE id=?", (cur.lastrowid,)).fetchone()
    return {"dedication": _public(row), "delete_token": token}


def _tokens(text: str) -> list[str]:
    return normalize(text).lower().split()


def _public(row: sqlite3.Row, brief: bool = False) -> dict:
    verses = json.loads(row["verses"])
    voice = None
    if row["voice_type"] and (row["voice_expires"] or 0) > time.time():
        voice = {"type": row["voice_type"], "marks": json.loads(row["voice_marks"] or "[]"), "expires": row["voice_expires"]}
    return {
        "id": row["pid"], "cursor": row["id"], "created": row["created"], "to": row["to_name"], "to_kind": row["to_kind"],
        "to_platform": row["to_platform"] or None, "from": row["from_name"],
        "message": row["message"], "kind": row["kind"], "title": row["title"], "poet": row["poet"],
        "verses": verses[:2] if brief else verses, "verse_count": len(verses), "poem": row["poem_id"],
        "painting": row["painting"], "seal": row["seal"], "recite": bool(row["recite"]), "voice": voice,
    }


# -- reading ------------------------------------------------------------------------------------
def browse(q: str = "", before: int | None = None, limit: int = PAGE, *, kind: str = "", platform: str = "") -> dict:
    """Newest first. `before`: the cursor of the last dedication already shown.
    kind "name": `q` begins the recipient's first name (أحمد = احمد, سارة = ساره, عبدالله = عبد الله).
    kind "handle": `q` begins the recipient's handle on `platform` (@Name = name).
    No kind: every word of `q` must begin a word of the recipient, whichever kind it is."""
    where, args = [VISIBLE], []
    if kind == "handle":
        platform, key = handle(q, platform, partial=True)
        where.append("to_kind='handle' AND to_platform=?")
        args.append(platform)
    elif kind == "name":
        key = first_name(q, partial=True)[1]
        where.append("to_kind='name'")
    else:
        key = ""
        for t in _tokens(q)[:4]:
            where.append("id IN (SELECT ded FROM words WHERE word >= ? AND word < ?)")
            args += [t, t + "\U0010ffff"]
    if key:
        where.append("to_key >= ? AND to_key < ?")
        args += [key, key + "\U0010ffff"]
    cond = " AND ".join(where)
    with _db() as con:
        total = con.execute(f"SELECT count(*) FROM dedications WHERE {cond}", args).fetchone()[0]
        rows = con.execute(f"SELECT * FROM dedications WHERE {cond} AND id < ? ORDER BY id DESC LIMIT ?",
                           (*args, before or 2**62, limit + 1)).fetchall()
    items = [_public(r, brief=True) for r in rows[:limit]]
    return {"items": items, "next": items[-1]["cursor"] if len(rows) > limit else None, "total": total}


def _row(con: sqlite3.Connection, pid: str, visible_only: bool = True) -> sqlite3.Row | None:
    if not _PID.fullmatch(pid or ""):
        return None
    return con.execute(f"SELECT * FROM dedications WHERE pid=?{' AND ' + VISIBLE if visible_only else ''}", (pid,)).fetchone()


def get(pid: str) -> dict | None:
    with _db() as con:
        row = _row(con, pid)
        return _public(row) if row else None


# -- the voice: public, as the page tells its sender before it is sent ----------------------------
def _sniff(data: bytes) -> str | None:
    if data[:4] == b"\x1a\x45\xdf\xa3":
        return "audio/webm"
    if data[4:8] == b"ftyp":
        return "audio/mp4"
    if data[:4] == b"OggS":
        return "audio/ogg"
    return None


def add_voice(pid: str, token: str, data: bytes, content_type: str) -> dict:
    s = get_settings()
    if not s.voice_letters:
        raise WallError(403, "voice_off", "حفظ الأصوات متوقف في هذا الموقع")
    if not data or len(data) > s.voice_max_mb * 1024 * 1024:
        raise WallError(413, "too_large", f"التسجيل أكبر من {s.voice_max_mb} ميغابايت")
    kind = _sniff(data)
    if kind is None or kind != (content_type or "").split(";")[0].strip().lower():
        raise WallError(415, "bad_voice", "صيغة التسجيل غير مقبولة")
    with _db() as con:
        row = _row(con, pid)
        if not row or not hmac.compare_digest(row["delete_hash"], _hash(token or "")):
            raise WallError(404, "not_found", "الإهداء غير موجود")
        if row["voice_type"] or time.time() - row["created"] > 3600:      # one voice, sent with the dedication
            raise WallError(409, "voice_set", "لهذا الإهداء صوته، ولا يُبدَّل")
        used = sum(p.stat().st_size for p in (_dir() / "voices").glob("*.bin"))
        if used + len(data) > s.voice_store_mb * 1024 * 1024:
            raise WallError(507, "store_full", "مساحة حفظ الأصوات ممتلئة الآن، نُشر الإهداء بلا صوت")
        _voice_path(pid).write_bytes(data)
        expires = int(time.time() + s.voice_ttl_days * 86400)
        # the codecs the recorder named ("audio/webm;codecs=opus") help the player, when they are plain
        full = content_type.strip() if re.fullmatch(r"audio/[\w.+-]+(;\s*codecs=[\w.,\s\"-]+)?", content_type.strip()) else kind
        con.execute("UPDATE dedications SET voice_type=?, voice_expires=? WHERE id=?", (full, expires, row["id"]))
        row = con.execute("SELECT * FROM dedications WHERE id=?", (row["id"],)).fetchone()
    return _public(row)


def voice(pid: str) -> tuple[Path, str] | None:
    with _db() as con:
        row = _row(con, pid)
    path = _voice_path(pid) if row else None
    if not row or not row["voice_type"] or (row["voice_expires"] or 0) < time.time() or not path.exists():
        return None
    return path, row["voice_type"]


# -- removing: the sender, the readers, the keeper of the site -------------------------------------
def _erase(con: sqlite3.Connection, row: sqlite3.Row):
    con.execute("DELETE FROM dedications WHERE id=?", (row["id"],))
    con.execute("DELETE FROM words WHERE ded=?", (row["id"],))
    con.execute("DELETE FROM reports WHERE ded=?", (row["id"],))
    _voice_path(row["pid"]).unlink(missing_ok=True)


def delete(pid: str, token: str) -> bool:
    """The sender's own delete: whatever its state, with the token they were given."""
    with _db() as con:
        row = _row(con, pid, visible_only=False)
        if not row or not hmac.compare_digest(row["delete_hash"], _hash(token or "")):
            return False
        _erase(con, row)
    return True


def report(pid: str, client: str) -> dict:
    """One report per reader. At `wall_report_threshold` different readers the dedication leaves the
    page until it is reviewed; one that was reviewed and approved stays."""
    s = get_settings()
    with _db() as con:
        row = _row(con, pid)
        if not row:
            raise WallError(404, "not_found", "الإهداء غير موجود")
        who = _who(con, client)
        if not _allow(con, "report", who, [(3600, s.wall_reports_per_hour)]):
            raise WallError(429, "too_many", "أرسلت بلاغات كثيرة، حاول لاحقاً")
        con.execute("INSERT OR IGNORE INTO reports VALUES(?,?,?)", (row["id"], who, int(time.time())))
        n = con.execute("SELECT count(*) FROM reports WHERE ded=?", (row["id"],)).fetchone()[0]
        hidden = n >= s.wall_report_threshold and row["status"] == "live"
        con.execute("UPDATE dedications SET reports=?, status=? WHERE id=?", (n, "hidden" if hidden else row["status"], row["id"]))
    if hidden:
        log.info("dedication %s hidden after %d reports", pid, n)
    return {"reported": True}


def review(status: str | None = "hidden", limit: int = 200) -> list[dict]:
    """For the keeper of the site: dedications by state (hidden = waiting for review), or the reported ones."""
    with _db() as con:
        if status:
            rows = con.execute("SELECT * FROM dedications WHERE status=? ORDER BY id DESC LIMIT ?", (status, limit)).fetchall()
        else:
            rows = con.execute("SELECT * FROM dedications WHERE reports>0 ORDER BY reports DESC, id DESC LIMIT ?", (limit,)).fetchall()
    return [{**_public(r), "status": r["status"], "reports": r["reports"]} for r in rows]


def moderate(pid: str, action: str) -> bool:
    """remove: gone for good. hide: off the page. restore: back on it, and reports no longer hide it."""
    with _db() as con:
        row = _row(con, pid, visible_only=False)
        if not row:
            return False
        if action == "remove":
            _erase(con, row)
        elif action in ("hide", "restore"):
            con.execute("UPDATE dedications SET status=? WHERE id=?", ("hidden" if action == "hide" else "approved", row["id"]))
        else:
            raise ValueError(action)
    log.info("dedication %s: %s", pid, action)
    return True


def sweep() -> int:
    """Delete the voices whose time is up (the words stay) and forget old rate-limit hits."""
    now = int(time.time())
    with _db() as con:
        rows = con.execute("SELECT id, pid FROM dedications WHERE voice_type IS NOT NULL AND voice_expires < ?", (now,)).fetchall()
        for r in rows:
            _voice_path(r["pid"]).unlink(missing_ok=True)
            con.execute("UPDATE dedications SET voice_type=NULL, voice_expires=NULL WHERE id=?", (r["id"],))
        con.execute("DELETE FROM hits WHERE ts < ?", (now - 2 * 86400,))
        kept = {r["pid"] for r in con.execute("SELECT pid FROM dedications WHERE voice_type IS NOT NULL")}
    for blob in (_dir() / "voices").glob("*.bin"):          # a voice without its dedication is never served
        if blob.stem not in kept and now - blob.stat().st_mtime > 60:
            blob.unlink(missing_ok=True)
    if rows:
        log.info("deleted %d expired public voices", len(rows))
    return len(rows)


def start_sweeper():
    def loop():
        while True:
            try:
                sweep()
            except Exception as e:  # noqa: BLE001 - the sweeper must keep running
                log.warning("wall sweep failed: %s", e)
            time.sleep(3600)

    threading.Thread(target=loop, daemon=True, name="wall-sweeper").start()
