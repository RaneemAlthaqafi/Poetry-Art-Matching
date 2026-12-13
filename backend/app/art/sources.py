"""Public-domain paintings from the Art Institute of Chicago API (no key, CC0 data, IIIF images).

Docs: https://api.artic.edu/docs/
"""
from __future__ import annotations

import logging
import time

import httpx

from ..config import get_settings

log = logging.getLogger(__name__)

AIC_SEARCH = "https://api.artic.edu/api/v1/artworks/search"
AIC_FIELDS = ["id", "title", "artist_title", "date_display", "image_id", "style_title",
              "classification_title", "thumbnail", "place_of_origin"]


def aic_image(image_id: str, width: int = 843) -> str:
    return f"https://www.artic.edu/iiif/2/{image_id}/full/{width},/0/default.jpg"


def fetch_aic_paintings(limit: int = 2000, page_size: int = 100) -> list[dict]:
    """Public-domain paintings with an image (AIC has ~1.9k)."""
    s = get_settings()
    # AIC search refuses to page past 1,000 hits, so page by id instead (keyset pagination).
    out: list[dict] = []
    last_id = 0
    with httpx.Client(headers={"User-Agent": s.http_user_agent}, timeout=30) as http:
        page = 1
        while len(out) < limit:
            query = {"bool": {"filter": [
                {"term": {"is_public_domain": True}},
                {"term": {"artwork_type_title.keyword": "Painting"}},
                {"exists": {"field": "image_id"}},
                {"range": {"id": {"gt": last_id}}},
            ]}}
            r = http.post(AIC_SEARCH, json={"query": query, "fields": AIC_FIELDS, "sort": [{"id": "asc"}],
                                            "limit": page_size})
            r.raise_for_status()
            data = r.json().get("data", [])
            if not data:
                break
            last_id = max(a["id"] for a in data)
            for a in data:
                if not a.get("image_id"):
                    continue
                thumb = a.get("thumbnail") or {}
                out.append({
                    "id": f"aic-{a['id']}",
                    "source": "Art Institute of Chicago",
                    "title": a.get("title") or "",
                    "artist": a.get("artist_title") or "",
                    "date": a.get("date_display") or "",
                    "style": a.get("style_title") or "",
                    "medium": a.get("classification_title") or "",
                    "origin": a.get("place_of_origin") or "",
                    "alt_text": thumb.get("alt_text") or "",
                    "lqip": thumb.get("lqip") or "",
                    "width": thumb.get("width"), "height": thumb.get("height"),
                    "image": aic_image(a["image_id"]),
                    "image_large": aic_image(a["image_id"], 1686),
                    "link": f"https://www.artic.edu/artworks/{a['id']}",
                })
            log.info("AIC page %d: %d paintings so far", page, len(out))
            page += 1
            time.sleep(0.4)
    return out[:limit]
