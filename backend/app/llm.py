"""Thin client for any OpenAI-compatible chat endpoint.

Works with free options (Google AI Studio + Gemma 4, OpenRouter `:free` models, local Ollama) and
paid ones (OpenRouter, DashScope). Three things keep it portable:
  * images are downloaded and sent inline as base64 data URLs, because not every endpoint fetches
    remote image URLs;
  * an optional requests-per-minute throttle (LLM_RPM) keeps bulk indexing inside free-tier limits;
  * if an endpoint rejects the system role (some Gemma deployments do), the instructions are folded
    into the user message and the call is retried.
"""
from __future__ import annotations

import base64
import json
import logging
import re
import threading
import time
from functools import lru_cache

import httpx
from openai import BadRequestError, OpenAI, RateLimitError

from .config import get_settings

log = logging.getLogger(__name__)


@lru_cache
def client() -> OpenAI:
    s = get_settings()
    return OpenAI(base_url=s.llm_base_url, api_key=s.llm_api_key or "none", timeout=s.llm_timeout,
                  max_retries=2)


# -- rate limit ---------------------------------------------------------------------------------
_rl_lock = threading.Lock()
_next_slot = 0.0


def _throttle():
    global _next_slot
    rpm = get_settings().llm_rpm
    if rpm <= 0:
        return
    with _rl_lock:
        now = time.monotonic()
        wait = _next_slot - now
        _next_slot = max(now, _next_slot) + 60.0 / rpm
    if wait > 0:
        time.sleep(wait)


# -- images -------------------------------------------------------------------------------------
@lru_cache(maxsize=256)
def _data_url(url: str) -> str:
    s = get_settings()
    r = httpx.get(url, headers={"User-Agent": s.http_user_agent}, timeout=30, follow_redirects=True)
    r.raise_for_status()
    mime = r.headers.get("content-type", "image/jpeg").split(";")[0]
    if not mime.startswith("image/"):
        raise ValueError(f"not an image: {url} ({mime})")
    return f"data:{mime};base64,{base64.b64encode(r.content).decode()}"


def _inline_images(content):
    if not get_settings().llm_inline_images or isinstance(content, str):
        return content
    out = []
    for part in content:
        if part.get("type") == "image_url" and part["image_url"]["url"].startswith("http"):
            part = {"type": "image_url", "image_url": {"url": _data_url(part["image_url"]["url"])}}
        out.append(part)
    return out


# -- JSON answers -------------------------------------------------------------------------------
def _extract_json(text: str):
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1)
    start = min([i for i in (text.find("{"), text.find("[")) if i >= 0], default=-1)
    if start < 0:
        raise ValueError(f"no JSON in model output: {text[:200]}")
    return json.loads(text[start:text.rfind("}" if text[start] == "{" else "]") + 1])


def _fold_system(system: str, content):
    """Put the instructions at the start of the user turn, for endpoints without a system role."""
    if isinstance(content, str):
        return f"{system}\n\n{content}"
    return [{"type": "text", "text": system}, *content]


def chat_json(model: str, system: str, user_content, max_tokens: int = 900, temperature: float = 0.3):
    """One chat call whose answer must be a JSON object. user_content may be a string or a list of
    OpenAI content parts (text + image_url) for vision models."""
    user_content = _inline_images(user_content)
    variants = [
        [{"role": "system", "content": system}, {"role": "user", "content": user_content}],
        [{"role": "user", "content": _fold_system(system, user_content)}],
    ]
    last_err: Exception | None = None
    for messages in variants:
        for attempt in range(3):
            _throttle()
            try:
                resp = client().chat.completions.create(model=model, temperature=temperature,
                                                        max_tokens=max_tokens, messages=messages)
                return _extract_json(resp.choices[0].message.content or "")
            except RateLimitError as e:          # free tiers: wait and retry
                last_err = e
                time.sleep(15 * (attempt + 1))
            except BadRequestError as e:          # e.g. "system role not supported": try next variant
                last_err = e
                log.info("model rejected request shape, retrying without system role: %s", e)
                break
    raise last_err or RuntimeError("LLM call failed")
