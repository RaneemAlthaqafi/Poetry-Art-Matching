"""Thin client for any OpenAI-compatible chat endpoint (OpenRouter, DashScope, vLLM, Ollama...)."""
from __future__ import annotations

import json
import logging
import re
from functools import lru_cache

from openai import OpenAI

from .config import get_settings

log = logging.getLogger(__name__)


@lru_cache
def client() -> OpenAI:
    s = get_settings()
    return OpenAI(base_url=s.llm_base_url, api_key=s.llm_api_key or "none", timeout=s.llm_timeout,
                  max_retries=2)


def _extract_json(text: str):
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1)
    start = min([i for i in (text.find("{"), text.find("[")) if i >= 0], default=-1)
    if start < 0:
        raise ValueError(f"no JSON in model output: {text[:200]}")
    return json.loads(text[start:text.rfind("}" if text[start] == "{" else "]") + 1])


def chat_json(model: str, system: str, user_content, max_tokens: int = 900, temperature: float = 0.3):
    """One chat call whose answer must be a JSON object. user_content may be a string or a list of
    OpenAI content parts (text + image_url) for vision models."""
    resp = client().chat.completions.create(
        model=model, temperature=temperature, max_tokens=max_tokens,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user_content}])
    return _extract_json(resp.choices[0].message.content or "")
