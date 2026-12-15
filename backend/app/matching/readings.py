"""Readings: the shared description of a painting (seen by a VLM) or a poem (imagined by an LLM)."""
from __future__ import annotations

import hashlib
import json
import logging

from ..config import get_settings
from ..llm import chat_json
from .prompts import PAINTING_SYSTEM, POEM_PROMPT_VERSION, POEM_SYSTEM

log = logging.getLogger(__name__)


def painting_reading(p: dict) -> dict:
    """Ask the VLM to look at the painting. Metadata is given as context, the image decides."""
    s = get_settings()
    meta = f"العنوان: {p['title']} {p.get('title_ar', '')} | الفنان: {p['artist']} | التاريخ: {p['date']} | الأسلوب: {p['style']}"
    content = [
        {"type": "image_url", "image_url": {"url": p["image"]}},
        {"type": "text", "text": f"{meta}\nصف هذه اللوحة وفق الصيغة المطلوبة."},
    ]
    return chat_json(s.vlm_model, PAINTING_SYSTEM, content, max_tokens=1100)


def metadata_reading(p: dict) -> dict:
    """Fallback without a VLM: the museum's own title, subject tags and metadata."""
    tags = ", ".join(p.get("tags") or [])
    scene = ". ".join(x for x in (p["title"], p.get("alt_text"), f"Subjects: {tags}" if tags else "") if x)
    return {"scene_ar": "", "scene_en": f"{scene}. {p.get('style', '')} by {p['artist']}, {p.get('date', '')}, "
                                         f"{p.get('origin', '')}.", "source": "metadata"}


def poem_reading(text: str, fail_fast: bool = False) -> dict:
    """The painting an LLM imagines for the poem. Cached on disk by text hash."""
    s = get_settings()
    # the prompt's version is part of the key, so a better prompt is not hidden behind old readings
    key = hashlib.sha256(f"{s.text_llm_model}|{POEM_PROMPT_VERSION}|{text}".encode()).hexdigest()[:24]
    path = s.cache_dir / "poems" / f"reading-{key}.json"
    if path.exists():
        return json.loads(path.read_text("utf-8"))
    r = chat_json(s.text_llm_model, POEM_SYSTEM, f"القصيدة:\n{text}", max_tokens=700, temperature=0.4,
                  fail_fast=fail_fast)
    path.write_text(json.dumps(r, ensure_ascii=False), "utf-8")
    return r
