"""The local poetry library: one read-only SQLite file built by build_library.py.

No network, no keys, no quotas: every query is answered from disk in a few milliseconds, and each
worker thread keeps its own read-only connection.
"""
from __future__ import annotations

import random
import sqlite3
import threading
from pathlib import Path

from ..config import get_settings
from .arabic import normalize
from .build_library import unpack

DATASET_CREDIT = {"text": "مجموعة أشعار (Ashaar)", "url": "https://huggingface.co/datasets/arbml/ashaar"}


class LibraryMissing(RuntimeError):
    pass


class Library:
    def __init__(self, path: Path):
        self.path = path
        self._local = threading.local()

    @property
    def available(self) -> bool:
        return self.path.exists()

    @property
    def db(self) -> sqlite3.Connection:
        con = getattr(self._local, "con", None)
        if con is None:
            if not self.available:
                raise LibraryMissing("المكتبة غير مبنية: شغّل python -m app.poetry.build_library")
            con = sqlite3.connect(f"file:{self.path.as_posix()}?mode=ro&immutable=1", uri=True,
                                  check_same_thread=False)
            con.row_factory = sqlite3.Row
            self._local.con = con
        return con

    # -- catalogue ------------------------------------------------------------------------------
    def stats(self) -> dict:
        poems, = self.db.execute("SELECT count(*) FROM poems").fetchone()
        poets, = self.db.execute("SELECT count(*) FROM poets").fetchone()
        return {"poems": poems, "poets": poets}

    def eras(self) -> list[dict]:
        rows = self.db.execute("SELECT e.id, e.name, count(p.id) n FROM eras e JOIN poems p ON p.era_id=e.id "
                               "GROUP BY e.id ORDER BY e.id")
        return [{"id": r["id"], "name": r["name"], "count": r["n"]} for r in rows]

    def meters(self) -> list[dict]:
        rows = self.db.execute("SELECT meter, count(*) n FROM poems WHERE meter IS NOT NULL GROUP BY meter "
                               "HAVING n >= 20 ORDER BY n DESC")
        return [{"name": r["meter"], "count": r["n"]} for r in rows]

    # -- search ---------------------------------------------------------------------------------
    def search(self, q: str, where: str = "all", limit: int = 20) -> dict:
        nq = normalize(q)
        if not nq:
            return {"poems": [], "poets": []}
        col = {"titles": "title", "verses": "body"}.get(where)
        phrase = '"' + nq + '"'
        words = " AND ".join('"' + w + '"' for w in nq.split())
        rows = []
        for expr in dict.fromkeys([phrase, words]):  # the exact phrase first, then all the words anywhere
            match = f"{col} : ({expr})" if col else expr
            seen = {r["id"] for r in rows}
            rows += [r for r in self.db.execute(
                "SELECT p.id, p.title, p.meter, p.verses, p.url, a.name poet, e.name era, "
                "bm25(poems_fts, 4.0, 1.0, 2.0) - 0.6 * ln(1 + a.poems) score FROM poems_fts f "
                "JOIN poems p ON p.id=f.rowid JOIN poets a ON a.id=p.poet_id JOIN eras e ON e.id=p.era_id "
                "WHERE poems_fts MATCH ? ORDER BY score LIMIT ?", (match, limit)) if r["id"] not in seen]
            if len(rows) >= limit:
                break
        rows = rows[:limit]
        poets = []
        if where != "verses":
            poets = [{"id": r["id"], "name": r["name"], "era": r["era"]} for r in self.db.execute(
                "SELECT a.id, a.name, e.name era FROM poets a JOIN eras e ON e.id=a.era_id "
                "WHERE a.norm LIKE ? ORDER BY (a.norm = ?) DESC, a.poems DESC LIMIT 8", (f"%{nq}%", nq))]
        return {"poems": [self._summary(r, nq) for r in rows], "poets": poets}

    def poet_poems(self, poet_id: int, page: int = 1, per_page: int = 50) -> dict:
        total, = self.db.execute("SELECT count(*) FROM poems WHERE poet_id=?", (poet_id,)).fetchone()
        rows = self.db.execute(
            "SELECT p.id, p.title, p.meter, p.verses, p.url, a.name poet, e.name era FROM poems p "
            "JOIN poets a ON a.id=p.poet_id JOIN eras e ON e.id=p.era_id WHERE p.poet_id=? "
            "ORDER BY p.id LIMIT ? OFFSET ?", (poet_id, per_page, (page - 1) * per_page))
        return {"poems": [self._summary(r) for r in rows],
                "meta": {"total": total, "last_page": max(1, -(-total // per_page)), "page": page}}

    # -- full poems -----------------------------------------------------------------------------
    def poem(self, poem_id: int) -> dict | None:
        r = self.db.execute(
            "SELECT p.*, a.name poet, e.name era FROM poems p JOIN poets a ON a.id=p.poet_id "
            "JOIN eras e ON e.id=p.era_id WHERE p.id=?", (poem_id,)).fetchone()
        if r is None:
            return None
        return {
            "id": r["id"], "source": "library", "title": r["title"], "poet": r["poet"], "poet_id": r["poet_id"],
            "era": r["era"], "meter": r["meter"], "rhyme": None, "theme": r["theme"], "layout": r["layout"],
            "verses": unpack(r["verses"]),
            "attribution": {"text": r["source"] or DATASET_CREDIT["text"], "url": r["url"] or DATASET_CREDIT["url"]},
        }

    def random_poem(self, era_id: int | None = None, meter: str | None = None) -> dict | None:
        """A random well-formed poem (has a meter, 3 to 40 verses' worth of text)."""
        where, args = ["p.meter IS NOT NULL", "p.quality >= 0.5"], []
        if era_id:
            where.append("p.era_id=?"); args.append(era_id)
        if meter:
            where.append("p.meter=?"); args.append(meter)
        cond = " AND ".join(where)
        top, = self.db.execute("SELECT max(id) FROM poems").fetchone()
        poem = None
        for _ in range(8):  # jump to a random id and take the next poem that fits: no full scan
            row = self.db.execute(f"SELECT p.id FROM poems p WHERE p.id >= ? AND {cond} ORDER BY p.id LIMIT 1",
                                  (random.randint(1, top), *args)).fetchone()
            if row is None:
                continue
            poem = self.poem(row[0])
            if 3 <= len(poem["verses"]) <= 40:
                return poem
        return poem

    @staticmethod
    def _summary(r: sqlite3.Row, nq: str = "") -> dict:
        verses = unpack(r["verses"])
        hit = next((v for v in verses if nq and nq in normalize(" ".join(v))), verses[0] if verses else [])
        return {"id": r["id"], "title": r["title"], "poet": r["poet"], "era": r["era"], "meter": r["meter"],
                "excerpt": " ... ".join(hit), "url": r["url"] or ""}


_library: Library | None = None


def get_library() -> Library:
    global _library
    if _library is None:
        _library = Library(get_settings().library_path)
    return _library
