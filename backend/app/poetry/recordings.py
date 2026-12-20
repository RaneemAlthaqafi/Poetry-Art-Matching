"""Real recordings of a poem: the poet reading it, or a famous singer performing it.

A small hand-checked list (recordings.json) of YouTube videos that allow embedding. Nothing is
fetched at request time: a poem is matched by its poet and a phrase from its title or opening
verses, so every copy of the poem in the library finds the same recording.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from .arabic import normalize

_FILE = Path(__file__).with_name("recordings.json")


@lru_cache(maxsize=1)
def _entries() -> list[dict]:
    out = []
    for e in json.loads(_FILE.read_text("utf-8")):
        out.append({**e, "_poet": normalize(e["poet"]), "_match": normalize(e["match"])})
    return out


def for_poem(poet: str | None, title: str | None, verses: list[list[str]] | None) -> list[dict]:
    """Recordings for this poem, the poet's own voice first."""
    p = normalize(poet or "")
    if not p:
        return []
    head = normalize(" ".join([title or ""] + [" ".join(v) for v in (verses or [])[:3]]))
    found, seen = [], set()
    for e in _entries():
        if (e["_poet"] in p or p in e["_poet"]) and e["_match"] in head and e["video"] not in seen:
            seen.add(e["video"])
            found.append(e)
    found.sort(key=lambda e: ("poet", "sung", "recited").index(e["kind"]))   # the poet's own voice first
    return [{"kind": e["kind"], "performer": e["performer"], "video": e["video"], "start": e.get("start", 0)}
            for e in found]


_featured: list[dict] | None = None


def featured(lib) -> list[dict]:
    """The library's poems that have a real recording, one per recording, in the list's order."""
    global _featured
    if _featured is None:
        out, seen = [], set()
        for e in _entries():
            for hit in lib.search(e["match"], "all", limit=12)["poems"]:
                if hit["id"] in seen:
                    continue
                poem = lib.poem(hit["id"])
                if poem and any(r["video"] == e["video"] for r in attach(poem)["recordings"]):
                    seen.add(hit["id"])
                    out.append(poem)
                    break
        # one voice after another, so the first screen is not a single singer's songs
        by_voice: dict[str, list[dict]] = {}
        for p in out:
            by_voice.setdefault(p["recordings"][0]["performer"], []).append(p)
        queues = sorted(by_voice.values(), key=len, reverse=True)
        _featured = [q[i] for i in range(len(queues[0]) if queues else 0) for q in queues if i < len(q)]
    return _featured


def attach(poem: dict) -> dict:
    poem["recordings"] = for_poem(poem.get("poet"), poem.get("title"), poem.get("verses"))
    return poem
