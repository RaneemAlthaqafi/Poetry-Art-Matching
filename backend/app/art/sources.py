"""Public-domain paintings from The Metropolitan Museum of Art Open Access API (no key, CC0).

Docs: https://metmuseum.github.io/  (v1.1 search is paginated with offset/limit; 80 req/s max)

Collections used:
  * European Paintings (department 11): every public-domain painting with an image (~2.7k)
  * Islamic Art (department 14): miniatures and manuscript paintings, a natural home for Arabic
    poetry (filtered to painting-like classifications)

(The Art Institute of Chicago API was the first choice, but its IIIF image server now answers
hotlinked images with an HTML block page, so neither browsers nor the VLM can load them.)
"""
from __future__ import annotations

import logging
import time
from collections import Counter

import httpx

from ..config import get_settings

log = logging.getLogger(__name__)

MET = "https://collectionapi.metmuseum.org/public/collection"
DEPARTMENTS = {11: "European Paintings", 14: "Islamic Art"}
ISLAMIC_KEEP = ("painting", "codices", "miniature", "album")


def _search_ids(http: httpx.Client, department: int, page_size: int = 500) -> list[int]:
    ids, offset = [], 0
    while True:
        r = http.get(f"{MET}/v1.1/search", params={"q": "painting", "hasImages": "true", "isPublicDomain": "true",
                                                   "departmentId": department, "limit": page_size, "offset": offset})
        r.raise_for_status()
        d = r.json()
        batch = d.get("objectIDs") or []
        ids += batch
        offset += len(batch)
        if not batch or offset >= d.get("total", 0):
            return ids


def _painting(o: dict) -> dict | None:
    if not (o.get("isPublicDomain") and o.get("primaryImageSmall")):
        return None
    if o.get("department") == "Islamic Art" and not any(
            k in (o.get("classification") or "").lower() for k in ISLAMIC_KEEP):
        return None
    small = o["primaryImageSmall"]
    return {
        "id": f"met-{o['objectID']}",
        "source": "The Metropolitan Museum of Art",
        "title": o.get("title") or "",
        "artist": o.get("artistDisplayName") or o.get("culture") or "",
        "date": o.get("objectDate") or "",
        "style": o.get("classification") or "",
        "medium": o.get("medium") or "",
        "origin": ", ".join(x for x in (o.get("culture"), o.get("country")) if x),
        "department": o.get("department") or "",
        "tags": [t["term"] for t in o.get("tags") or [] if t.get("term")],
        "alt_text": "",
        "image": small,
        "thumb": small.replace("/web-large/", "/mobile-large/"),
        "image_large": o.get("primaryImage") or small,
        "link": o.get("objectURL") or f"https://www.metmuseum.org/art/collection/search/{o['objectID']}",
    }


def fetch_paintings(limit: int = 4000, rate: float = 6.0) -> list[dict]:
    """The Met blocks bursts well below its documented 80 req/s, so object records are fetched one
    at a time at `rate` requests per second, backing off when a request is refused."""
    s = get_settings()
    statuses: Counter = Counter()
    with httpx.Client(headers={"User-Agent": s.http_user_agent}, timeout=30) as http:
        ids: list[int] = []
        for dep, name in DEPARTMENTS.items():
            got = _search_ids(http, dep)
            log.info("Met %s: %d candidate objects", name, len(got))
            ids += got

        def get(oid: int) -> dict | None:
            for attempt in range(4):
                try:
                    r = http.get(f"{MET}/v1/objects/{oid}")
                except httpx.HTTPError:
                    r = None
                if r is not None and r.status_code == 200 and "json" in r.headers.get("content-type", ""):
                    statuses["ok"] += 1
                    return _painting(r.json())
                if r is not None and r.status_code == 404:
                    statuses["404"] += 1
                    return None
                statuses[str(r.status_code if r is not None else "error")] += 1
                time.sleep(5 * 2 ** attempt)
            return None

        out: list[dict] = []
        for n, oid in enumerate(ids, 1):
            t = time.monotonic()
            p = get(oid)
            if p:
                out.append(p)
            if n % 250 == 0:
                log.info("Met objects %d/%d, %d paintings kept %s", n, len(ids), len(out), dict(statuses))
            if len(out) >= limit:
                break
            time.sleep(max(0.0, 1 / rate - (time.monotonic() - t)))
    return out
