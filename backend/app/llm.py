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
import hashlib
import json
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

import httpx
from openai import APIStatusError, BadRequestError, InternalServerError, OpenAI, RateLimitError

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
def image_bytes(url: str) -> tuple[bytes, str]:
    """Image bytes + MIME type, cached on disk so the rerank never downloads a painting twice."""
    s = get_settings()
    path = s.cache_dir / "images" / (hashlib.sha256(url.encode()).hexdigest()[:24] + ".img")
    if path.exists():
        data = path.read_bytes()
        return data, "image/png" if data[:4] == b"\x89PNG" else "image/jpeg"
    r = httpx.get(url, headers={"User-Agent": s.http_user_agent}, timeout=30, follow_redirects=True)
    r.raise_for_status()
    mime = r.headers.get("content-type", "image/jpeg").split(";")[0]
    if not mime.startswith("image/"):
        raise ValueError(f"not an image: {url} ({mime})")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(r.content)
    return r.content, mime


def _data_url(url: str) -> str:
    data, mime = image_bytes(url)
    return f"data:{mime};base64,{base64.b64encode(data).decode()}"


def _inline_images(content):
    if not get_settings().llm_inline_images or isinstance(content, str):
        return content
    urls = [p["image_url"]["url"] for p in content
            if p.get("type") == "image_url" and p["image_url"]["url"].startswith("http")]
    with ThreadPoolExecutor(max(1, min(8, len(urls)))) as pool:    # fetch the candidates in parallel
        inlined = dict(zip(urls, pool.map(_data_url, urls)))
    return [{"type": "image_url", "image_url": {"url": inlined[p["image_url"]["url"]]}}
            if p.get("type") == "image_url" and p["image_url"]["url"] in inlined else p for p in content]


# -- JSON answers -------------------------------------------------------------------------------
def _strip_thoughts(text: str) -> str:
    """Drop the reasoning some models (Gemma 4) put before the answer: <thought>...</thought>."""
    text = re.sub(r"<(thought|think)>.*?</\1>", "", text, flags=re.S)
    return re.sub(r"^\s*<(thought|think)>.*", "", text, flags=re.S)  # unterminated: nothing usable


def _extract_json(text: str):
    text = _strip_thoughts(text).strip()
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


_exhausted: dict[str, float] = {}   # model -> time its quota error was seen (live calls skip it a while)
QUOTA_COOLDOWN = 600


def chat_json(model: str, system: str, user_content, max_tokens: int = 900, temperature: float = 0.3,
              fail_fast: bool = False):
    """One chat call whose answer must be a JSON object. user_content may be a string or a list of
    OpenAI content parts (text + image_url) for vision models.

    fail_fast is for calls a visitor waits on: one attempt, no sleeping on 429/503, and after a quota
    error the model is skipped for QUOTA_COOLDOWN seconds so the next visitors are not slowed down."""
    if fail_fast and time.monotonic() - _exhausted.get(model, -1e9) < QUOTA_COOLDOWN:
        raise RuntimeError(f"{model}: quota cooldown")
    user_content = _inline_images(user_content)
    max_tokens = max(max_tokens, get_settings().llm_min_tokens)  # room for models that think first
    variants = [
        [{"role": "system", "content": system}, {"role": "user", "content": user_content}],
        [{"role": "user", "content": _fold_system(system, user_content)}],
    ]
    last_err: Exception | None = None
    for messages in variants:
        for attempt in range(1 if fail_fast else 3):
            if not fail_fast:
                _throttle()
            try:
                resp = client().chat.completions.create(model=model, temperature=temperature,
                                                        max_tokens=max_tokens, messages=messages)
                return _extract_json(resp.choices[0].message.content or "")
            except (ValueError, json.JSONDecodeError) as e:  # no JSON (e.g. cut off while thinking)
                last_err = e
                log.info("no JSON in answer (attempt %d): %s", attempt + 1, str(e)[:120])
            except (RateLimitError, InternalServerError) as e:  # free tiers: 429 / 503 overloaded
                last_err = e
                if fail_fast:
                    if isinstance(e, RateLimitError):
                        _exhausted[model] = time.monotonic()
                    raise
                time.sleep(20 * (attempt + 1))
            except BadRequestError as e:          # e.g. "system role not supported": try next variant
                last_err = e
                log.info("model rejected request shape, retrying without system role: %s", e)
                break
            except APIStatusError as e:
                if e.status_code != 402:
                    raise
                _exhausted[model] = time.monotonic()   # prepaid credit ran out: no retry can help
                log.warning("%s: the provider says the credit is spent (402)", model)
                raise
    raise last_err or RuntimeError("LLM call failed")
