"""Client for the official Aldiwan API (https://developers.aldiwan.net, base https://api.aldiwan.net/v1).

Rules from the API's content-rights policy that this client follows:
  * every poem keeps the `attribution` the API returns and a link to its page on aldiwan.net;
  * responses are cached for at most 24 hours (in memory here), never archived;
  * no bulk extraction: poems are fetched one at a time, when a visitor asks for them.

Only GET /poems/{id} returns full text and it counts against the full-text quota (free plan:
10/day), so search results carry excerpts and the full text is fetched on selection.
"""
from __future__ import annotations

import logging
import random
import threading
import time
from typing import Any

import httpx

from ..config import get_settings

log = logging.getLogger(__name__)

CACHE_TTL = 6 * 3600          # well inside the 24 h the policy allows


class AldiwanError(RuntimeError):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(f"{status} {code}: {message}")
        self.status, self.code, self.message = status, code, message


class _TTLCache:
    def __init__(self, ttl: float, max_items: int = 2000):
        self.ttl, self.max_items = ttl, max_items
        self._d: dict[Any, tuple[float, Any]] = {}
        self._lock = threading.Lock()

    def get(self, key):
        with self._lock:
            hit = self._d.get(key)
            if hit and time.time() - hit[0] < self.ttl:
                return hit[1]
            self._d.pop(key, None)
            return None

    def set(self, key, value):
        with self._lock:
            if len(self._d) >= self.max_items:
                now = time.time()
                for k in [k for k, (t, _) in self._d.items() if now - t >= self.ttl] or list(self._d)[:200]:
                    self._d.pop(k, None)
            self._d[key] = (time.time(), value)


def split_verses(text: str, layout: str) -> list[list[str]]:
    """API text -> [[صدر, عجز], ...] for hemistichs, [[line], ...] for free verse / stanzas."""
    lines = [ln.strip() for ln in (text or "").splitlines()]
    if layout == "hemistichs":
        body = [ln for ln in lines if ln]
        return [body[i:i + 2] for i in range(0, len(body), 2)]
    return [[ln] for ln in lines if ln]


class AldiwanClient:
    def __init__(self):
        s = get_settings()
        self.base = s.aldiwan_api_url.rstrip("/")
        self.key = s.aldiwan_api_key
        self._http = httpx.Client(timeout=20, headers={
            "Authorization": f"Bearer {self.key}", "Accept": "application/json",
            "User-Agent": s.http_user_agent})
        self._cache = _TTLCache(CACHE_TTL)
        self.last_quota: dict[str, str] = {}

    @property
    def enabled(self) -> bool:
        return bool(self.key)

    def _get(self, path: str, **params) -> dict:
        params = {k: v for k, v in params.items() if v not in (None, "")}
        key = (path, tuple(sorted(params.items())))
        hit = self._cache.get(key)
        if hit is not None:
            return hit
        if not self.enabled:
            raise AldiwanError(503, "missing_api_key", "ALDIWAN_API_KEY is not set")
        r = self._http.get(self.base + path, params=params)
        self.last_quota = {k: v for k, v in r.headers.items() if "quota" in k.lower() or "ratelimit" in k.lower()}
        if r.status_code >= 400:
            try:
                err = r.json().get("error", {})
            except ValueError:
                err = {}
            raise AldiwanError(r.status_code, err.get("code", "http_error"), err.get("message", r.text[:200]))
        data = r.json()
        self._cache.set(key, data)
        return data

    # -- catalogue ------------------------------------------------------------------------------
    def eras(self) -> list[dict]:
        return self._get("/eras")["data"]

    def meters(self) -> list[dict]:
        return self._get("/meters")["data"]

    def poets(self, q: str | None = None, page: int = 1, per_page: int = 20) -> dict:
        return self._get("/poets", q=q, page=page, per_page=per_page)

    def poems(self, page: int = 1, per_page: int = 20, poet_id: int | None = None,
              era_id: int | None = None, meter: str | None = None) -> dict:
        return self._get("/poems", page=page, per_page=per_page, poet_id=poet_id, era_id=era_id, meter=meter)

    def search(self, q: str, where: str = "all", per_page: int = 20) -> dict:
        return self._get("/search", q=q, type="all", per_page=per_page, include="match", **{"in": where})

    def poet_poems(self, poet_id: int, page: int = 1, per_page: int = 50) -> dict:
        return self._get(f"/poets/{poet_id}/poems", page=page, per_page=per_page)

    # -- full text (counts against the full-text quota) ------------------------------------------
    def poem(self, poem_id: int) -> dict:
        p = self._get(f"/poems/{poem_id}")["data"]
        return normalize_poem(p)

    def random_poem_summary(self, era_id: int | None = None, meter: str | None = None) -> dict:
        """A random poem summary (general quota only): pick a random page of the filtered list."""
        count = self._get("/poems/count", era_id=era_id, meter=meter)["data"]["count"]
        per_page = 50
        pages = max(1, min(1000, (count + per_page - 1) // per_page))
        page = random.randint(1, pages)
        items = self.poems(page=page, per_page=per_page, era_id=era_id, meter=meter)["data"]
        if not items:
            raise AldiwanError(404, "not_found", "no poems")
        return random.choice(items)


def normalize_poem(p: dict) -> dict:
    """API poem -> the shape the frontend uses."""
    layout = p.get("display_layout") or "lines"
    attribution = p.get("attribution") or {}
    return {
        "id": p["id"],
        "source": "aldiwan",
        "title": p.get("title") or "",
        "poet": (p.get("poet") or {}).get("name") or "",
        "poet_id": (p.get("poet") or {}).get("id"),
        "era": (p.get("era") or {}).get("name") or "",
        "meter": p.get("meter"),
        "rhyme": p.get("rhyme"),
        "layout": layout,
        "verses": split_verses(p.get("text") or "", layout),
        "attribution": {"text": attribution.get("text") or "الديوان", "url": attribution.get("url") or
                        f"https://www.aldiwan.net/poem{p['id']}.html"},
    }


def normalize_summary(p: dict) -> dict:
    match = p.get("match") or {}
    return {
        "id": p["id"],
        "title": p.get("title") or "",
        "poet": (p.get("poet") or {}).get("name") or "",
        "era": (p.get("era") or {}).get("name") or "",
        "meter": p.get("meter"),
        "excerpt": match.get("text") or p.get("excerpt") or "",
        "url": (p.get("attribution") or {}).get("url") or f"https://www.aldiwan.net/poem{p['id']}.html",
    }


_client: AldiwanClient | None = None


def get_aldiwan() -> AldiwanClient:
    global _client
    if _client is None:
        _client = AldiwanClient()
    return _client
