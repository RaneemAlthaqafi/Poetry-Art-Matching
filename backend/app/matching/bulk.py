"""Read thousands of paintings on free tiers: several models at once, each inside its own limits.

Every painting gets the same reading as before (prompts.PAINTING_SYSTEM). What changes is the plumbing:
  * the image is fetched once, shrunk to 768 px (JPEG q80) and kept on disk: a third of the tokens,
    and a retry never downloads again. Each image host is asked at its own pace by its own thread
    (Wikimedia Commons one request a second), apart from the models;
  * each model has its own requests-per-minute pace and worker threads; a 429 pauses that model (as
    long as the answer says, else doubling), a 503 makes one thread wait a few seconds, a daily-quota
    429 retires the model for the run, and its paintings go back to the queue for the other models;
  * every answer is validated (all fields present and non-empty, family_friendly a real boolean); a
    malformed one is asked again once, and a painting that fails on every attempt is dropped;
  * readings are appended to the JSONL as they arrive, so the run resumes where it stopped.
"""
from __future__ import annotations

import base64
import io
import json
import logging
import queue
import random
import re
import threading
import time
import urllib.request
from pathlib import Path

from openai import APIConnectionError, APIStatusError, APITimeoutError, RateLimitError

from ..config import get_settings
from ..llm import _extract_json, client
from .prompts import PAINTING_SYSTEM

log = logging.getLogger(__name__)

USER_AGENT = "OpenAccessArtIndex/1.0 (public-domain collection builder; polite, cached)"
LONG_SIDE = 768
# model -> (requests per minute kept under the free tier's limit, threads). Measured on Google AI
# Studio's free tier: Gemma 4 allows 30 a minute per model and thinks for 30-40 s per painting,
# Flash-Lite allows 15 a minute and answers in 2-3 s.
FREE_MODELS: dict[str, tuple[int, int]] = {
    "gemma-4-31b-it": (28, 20),
    "gemma-4-26b-a4b-it": (28, 20),
    "gemini-3.1-flash-lite-preview": (13, 3),
    "gemini-3-flash-preview": (8, 3),
}
MAX_ATTEMPTS = 4          # per painting, over all models

_LISTS = ("mood", "emotions", "themes", "symbols", "colors", "verses_ar", "motifs_ar")


def validate(r) -> str | None:
    """What is wrong with a reading, or None."""
    if not isinstance(r, dict):
        return "not an object"
    for k in ("scene_ar", "scene_en"):
        if not isinstance(r.get(k), str) or len(r[k].strip()) < 20:
            return f"{k} missing"
    for k in _LISTS:
        v = r.get(k)
        if not isinstance(v, list) or not v or not all(isinstance(x, str) and x.strip() for x in v):
            return f"{k} missing"
    if len(r["verses_ar"]) < 2:
        return "verses_ar too short"
    if not isinstance(r.get("family_friendly"), bool):
        return "family_friendly not a boolean"
    if not re.search(r"[\u0600-\u06FF]", r["scene_ar"]) or not re.search(r"[A-Za-z]", r["scene_en"]):
        return "scene in the wrong language"
    return None


# -- images -----------------------------------------------------------------------------------------
class Busy(Exception):
    """The image host asks us to slow down (429, 5xx, a timeout): try again later, nothing is wrong."""


def small_image(p: dict, folder: Path) -> bytes:
    """The painting as a JPEG no larger than 768 px, from disk or fetched and shrunk once."""
    from PIL import Image
    path = folder / f"{p['id']}.jpg"
    if path.exists():
        return path.read_bytes()
    try:
        req = urllib.request.Request(p["image"], headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=60) as r:
            data = r.read()
    except OSError as e:
        if getattr(e, "code", 0) in (400, 403, 404, 410, 422):       # gone, or too large to render
            raise ValueError(f"HTTP {e.code}") from e
        raise Busy(str(e)[:80]) from e
    Image.MAX_IMAGE_PIXELS = 300_000_000
    im = Image.open(io.BytesIO(data))
    im.draft("RGB", (LONG_SIDE, LONG_SIDE))
    im = im.convert("RGB")
    if min(im.size) < 200:
        raise ValueError(f"image too small: {im.size}")
    im.thumbnail((LONG_SIDE, LONG_SIDE), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    im.save(out, "JPEG", quality=80, optimize=True)
    folder.mkdir(parents=True, exist_ok=True)
    path.write_bytes(out.getvalue())
    return out.getvalue()


def _fetch_host(works: list[dict], folder: Path, ready: queue.Queue, gone, later, gap: float):
    """One thread per image host, `gap` seconds between requests. When the host says slow down, the
    thread rests (30 s, doubling) and widens its gap; a work still refused after that is left for
    the next run, not dropped."""
    rest = 30.0
    for p in works:
        for attempt in range(5):
            t = time.monotonic()
            try:
                small_image(p, folder)
                ready.put((p, 0))
                break
            except Busy as e:
                log.info("%s asks to slow down (%s): resting %.0f s", p["image"].split("/")[2], e, rest)
                time.sleep(rest)
                rest, gap = min(rest * 2, 300), min(gap * 1.5, 6)
            except Exception as e:  # noqa: BLE001 - no image, no reading
                gone(p, f"image: {str(e)[:120]}")
                break
            finally:
                time.sleep(max(0.0, gap - (time.monotonic() - t)))
        else:
            later(p)
        if rest > 30 and attempt == 0:
            rest = max(30.0, rest / 2)


# -- one model's pace -------------------------------------------------------------------------------
class Pace:
    def __init__(self, model: str, rpm: int):
        self.model, self.gap = model, 60.0 / rpm
        self.lock = threading.Lock()
        self.next = 0.0
        self.paused_until = 0.0
        self.backoff = 15.0
        self.retired = False
        self.last_ok = time.monotonic()
        self.ok = self.failed = self.tokens_in = self.tokens_out = 0

    def wait(self) -> bool:
        while not self.retired:
            with self.lock:
                now = time.monotonic()
                start = max(self.next, self.paused_until)
                if start <= now:
                    self.next = now + self.gap
                    return True
            time.sleep(min(start - now, 5.0))
        return False

    def pause(self, seconds: float | None = None):
        """Rest for `seconds`, or for a backoff that doubles each time the model fails again after a
        rest. A model that has answered nothing for 20 minutes is retired for the run."""
        with self.lock:
            now = time.monotonic()
            if seconds is None:
                if now < self.paused_until:               # the other threads of the same failed burst
                    return
                seconds, self.backoff = self.backoff, min(self.backoff * 2, 300)
                if now - self.last_ok > 1200:
                    log.warning("%s: no answer for 20 minutes, retired for this run", self.model)
                    self.retired = True
            self.paused_until = max(self.paused_until, now + seconds)

    def busy(self):
        """An overloaded answer (503). Not a reason to stop, unless nothing has come back for 20 minutes."""
        if time.monotonic() - self.last_ok > 1200 and not self.retired:
            log.warning("%s: no answer for 20 minutes, retired for this run", self.model)
            self.retired = True

    def good(self, usage):
        with self.lock:
            self.ok += 1
            self.backoff = 15.0
            self.last_ok = time.monotonic()
            self.tokens_in += getattr(usage, "prompt_tokens", 0) or 0
            self.tokens_out += getattr(usage, "completion_tokens", 0) or 0


def _ask(model: str, p: dict, image: bytes, note: str = ""):
    meta = (f"العنوان: {p['title']} {p.get('title_ar', '')} | الفنان: {p['artist']} | التاريخ: {p['date']} | "
            f"الأسلوب: {p.get('style', '')}")
    content = [
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(image).decode()}},
        {"type": "text", "text": f"{meta}\nصف هذه اللوحة وفق الصيغة المطلوبة.{note}"},
    ]
    resp = client().with_options(max_retries=0, timeout=150).chat.completions.create(
        model=model, temperature=0.3, max_tokens=max(1100, get_settings().llm_min_tokens),
        messages=[{"role": "system", "content": PAINTING_SYSTEM}, {"role": "user", "content": content}])
    return _extract_json(resp.choices[0].message.content or ""), resp.usage


def read_paintings(paintings: list[dict], cache_path: Path, models: dict[str, tuple[int, int]] | None = None,
                   budget: dict[str, int] | None = None) -> dict:
    """Read every painting not yet in cache_path; returns counts, throughput and tokens per model.
    `budget` caps the calls a model may make in this run (to leave some of a daily quota alone)."""
    s = get_settings()
    models = models or FREE_MODELS
    budget = dict(budget or {})
    folder = s.cache_dir / "read_images"
    dropped_path = cache_path.with_suffix(".dropped.jsonl")
    done = set()
    for path in (cache_path, dropped_path):
        if path.exists():
            done |= {json.loads(line)["id"] for line in path.read_text("utf-8").splitlines() if line.strip()}
    todo: queue.Queue = queue.Queue()               # works whose small image is on disk
    waiting = [p for p in paintings if p["id"] not in done]
    n_todo = len(waiting)
    log.info("reading %d paintings (%d already done) with %s", n_todo, len(paintings) - n_todo, list(models))
    if not n_todo:
        return {"read": 0, "dropped": 0, "left": 0}
    paces = {m: Pace(m, rpm) for m, (rpm, _) in models.items()}
    write_lock = threading.Lock()
    state = {"read": 0, "dropped": 0, "pending": n_todo, "no_image_yet": 0}
    t0 = time.monotonic()
    out = cache_path.open("a", encoding="utf-8")
    drop = dropped_path.open("a", encoding="utf-8")

    def finish(p: dict, reading: dict | None, why: str = "", model: str = ""):
        with write_lock:
            if reading is not None:
                out.write(json.dumps({"id": p["id"], "model": model, "reading": reading}, ensure_ascii=False) + "\n")
                out.flush()
                state["read"] += 1
            else:
                drop.write(json.dumps({"id": p["id"], "why": why}, ensure_ascii=False) + "\n")
                drop.flush()
                state["dropped"] += 1
            state["pending"] -= 1
            n = state["read"] + state["dropped"]
            if n % 50 == 0:
                mins = (time.monotonic() - t0) / 60
                log.info("read %d, dropped %d, left %d: %.1f a minute | %s", state["read"], state["dropped"],
                         state["pending"], n / mins, {m: pc.ok for m, pc in paces.items()})

    def later(p: dict):                     # the image host would not serve it now: the next run tries again
        with write_lock:
            state["no_image_yet"] += 1
            state["pending"] -= 1

    # images arrive from each host at that host's pace (Wikimedia: one a second; museums' CDNs: faster)
    by_host: dict[str, list[dict]] = {}
    for p in waiting:
        if (folder / f"{p['id']}.jpg").exists():
            todo.put((p, 0))
        else:
            by_host.setdefault(p["image"].split("/")[2], []).append(p)
    fetchers = []
    for host, works in by_host.items():
        n, gap = (1, 1.0) if "wikimedia" in host else (4, 0.1)
        fetchers += [threading.Thread(target=_fetch_host, daemon=True, name=f"img-{host}-{i}",
                                      args=(works[i::n], folder, todo, lambda p, why: finish(p, None, why), later, gap))
                     for i in range(n)]
    for t in fetchers:
        t.start()

    def again(p: dict, attempts: int, why: str):
        if attempts + 1 >= MAX_ATTEMPTS:
            finish(p, None, why)
        else:
            todo.put((p, attempts + 1))

    def work(model: str):
        pace = paces[model]
        while state["pending"] > 0 and not pace.retired:
            try:
                p, attempts = todo.get(timeout=3)
            except queue.Empty:
                continue
            image = small_image(p, folder)                    # on disk since the fetch stage
            if not pace.wait():
                todo.put((p, attempts))
                break
            with pace.lock:
                if model in budget:
                    if budget[model] <= 0:
                        pace.retired = True
                    budget[model] -= 1
            if pace.retired:
                todo.put((p, attempts))
                break
            try:
                r, usage = _ask(model, p, image)
                problem = validate(r)
                if problem:                                   # asked again once, told what was wrong
                    pace.wait()
                    r, usage = _ask(model, p, image, f"\n(الإجابة السابقة ناقصة: {problem}. أعد الكائن كاملاً.)")
                    problem = validate(r)
                if problem:
                    pace.failed += 1
                    again(p, attempts + 1, f"malformed: {problem}")       # counts double: two calls spent
                else:
                    pace.good(usage)
                    finish(p, r, model=model)
            except RateLimitError as e:
                body = getattr(getattr(e, "response", None), "text", "") or str(e)
                todo.put((p, attempts))                       # the model's limit, not the painting's fault
                if "PerDay" in body:
                    log.warning("%s: daily quota used up, retired for this run", model)
                    pace.retired = True
                else:
                    m = re.search(r"retry in ([\d.]+)s", body)
                    log.info("%s: rate limit, resting %s s", model, m.group(1) if m else pace.backoff)
                    pace.pause(min(float(m.group(1)) + 1, 90) if m else None)
            except (APITimeoutError, APIConnectionError) as e:
                log.info("%s on %s: %s", model, p["id"], type(e).__name__)
                pace.failed += 1
                pace.pause(10)
                again(p, attempts, "timeout")
            except APIStatusError as e:
                pace.failed += 1
                log.info("%s on %s: HTTP %s", model, p["id"], e.status_code)
                if e.status_code >= 500:                      # "high demand": this thread waits a little;
                    todo.put((p, attempts))                   # the others keep trying, most get through
                    pace.busy()
                    time.sleep(6 + 6 * random.random())
                else:                                         # 400: this image or prompt is refused
                    again(p, attempts + 1, f"refused: {e.status_code}")
            except Exception as e:  # noqa: BLE001 - no JSON, an empty answer: the painting is never lost
                pace.failed += 1
                log.info("%s on %s: %s %s", model, p["id"], type(e).__name__, str(e)[:100])
                again(p, attempts, f"no JSON: {str(e)[:80]}")

    threads = [threading.Thread(target=work, args=(m,), daemon=True, name=f"{m}-{i}")
               for m, (_, n) in models.items() for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    out.close()
    drop.close()
    mins = (time.monotonic() - t0) / 60
    report = {"read": state["read"], "dropped": state["dropped"], "left": state["pending"] + state["no_image_yet"],
              "minutes": round(mins, 1), "per_minute": round((state["read"] + state["dropped"]) / max(mins, 1e-9), 1),
              "models": {m: {"ok": pc.ok, "failed": pc.failed, "tokens_in": pc.tokens_in, "tokens_out": pc.tokens_out,
                             "retired": pc.retired} for m, pc in paces.items()}}
    log.info("reading done: %s", json.dumps(report))
    return report
