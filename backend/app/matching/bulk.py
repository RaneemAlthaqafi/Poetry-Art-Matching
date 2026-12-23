"""Read thousands of paintings on free tiers: several models at once, each inside its own limits.

Every painting gets the same reading as before (prompts.PAINTING_SYSTEM). What changes is the plumbing:
  * the image is fetched once, shrunk to 768 px (JPEG q80) and kept on disk: a third of the tokens,
    and a retry never downloads again. Each image host is asked at its own pace by its own thread
    (Wikimedia Commons one request every 2.5 s), apart from the models;
  * each model has its own requests-per-minute pace and worker threads; a 429 pauses that model (as
    long as the answer says, else doubling), a 503 makes one thread wait a few seconds, a daily-quota
    429 retires the model for the run, and its paintings go back to the queue for the other models;
  * limits count requests, not images, so a request carries several paintings, each numbered and
    answered in order; a painting whose answer is malformed is asked again alone;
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
import urllib.parse
import urllib.request
from pathlib import Path

from openai import APIConnectionError, APIStatusError, APITimeoutError, RateLimitError

from ..config import get_settings
from ..llm import _extract_json, client
from .prompts import PAINTING_SYSTEM

log = logging.getLogger(__name__)

USER_AGENT = "OpenAccessArtIndex/1.0 (public-domain collection builder; polite, cached)"
LONG_SIDE = 768
# model -> (requests per minute kept under the free tier's limit, threads, paintings per request).
# Measured on Google AI Studio's free tier: Gemma 4 allows 30 requests a minute per model, thinks for
# 30-40 s per painting and is often overloaded (503); Flash-Lite allows 15 a minute and answers in 2-3 s;
# Flash allows 20 requests a day. Limits count requests, so several paintings share one.
FREE_MODELS: dict[str, tuple[int, int, int]] = {     # ...and paintings per request
    "gemma-4-31b-it": (28, 20, 2),
    "gemma-4-26b-a4b-it": (28, 20, 2),
    "gemini-3.1-flash-lite-preview": (13, 4, 4),
    "gemini-3.1-flash-lite": (13, 4, 4),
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


def _get(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": USER_AGENT}), timeout=60) as r:
        return r.read()


def _commons_thumb(url: str, width: int = 960) -> str:
    """The address of a file's stored 960 px thumbnail on upload.wikimedia.org: no redirect, and no
    rendering on request, which is what Commons rations."""
    import hashlib
    name = urllib.parse.unquote(url.split("Special:FilePath/")[1].split("?")[0]).replace(" ", "_")
    h, q = hashlib.md5(name.encode()).hexdigest(), urllib.parse.quote(name)
    tail = "" if name.lower().endswith((".jpg", ".jpeg", ".png")) else ".jpg"
    return f"https://upload.wikimedia.org/wikipedia/commons/thumb/{h[0]}/{h[:2]}/{q}/{width}px-{q}{tail}"


def small_image(p: dict, folder: Path) -> bytes:
    """The painting as a JPEG no larger than 768 px, from disk or fetched and shrunk once."""
    from PIL import Image
    path = folder / f"{p['id']}.jpg"
    if path.exists():
        return path.read_bytes()
    try:
        url = urllib.parse.quote(p["image"], safe=":/?&=%+,;@()!*'~#$[]")       # some museum file names hold spaces
        if "Special:FilePath/" in url:
            # Commons serves an unnamed client the thumbnails it already holds and refuses (429) to render
            # new ones: ask for the two common stored sizes, and leave the file for later if it has neither
            try:
                data = _get(_commons_thumb(url, 960))
            except OSError:
                time.sleep(2.0)
                data = _get(_commons_thumb(url, 1280))
        else:
            data = _get(url)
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
    """One thread per image host, `gap` seconds between requests. A work the host will not serve now
    (429: often one very large original it must scale) goes to the back of the line while the others
    go on; refused three times, it is left for the next run, not dropped. Several refusals in a row
    mean the host wants a slower client: the thread rests a minute."""
    line = [(p, 0) for p in works]
    refused = 0
    while line:
        p, tries = line.pop(0)
        t = time.monotonic()
        try:
            small_image(p, folder)
            ready.put((p, 0))
            refused = 0
        except Busy as e:
            refused += 1
            log.info("%s will not serve %s now (%s)", p["image"].split("/")[2], p["id"], e)
            if tries < 1 and "wikimedia" not in p["image"]:
                line.append((p, tries + 1))
            else:
                later(p)
            if refused >= 10:
                time.sleep(60)
                refused = 0
        except Exception as e:  # noqa: BLE001 - no image, no reading
            gone(p, f"image: {str(e)[:120]}")
        time.sleep(max(0.0, gap - (time.monotonic() - t)))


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
        self.cost = 0.0                   # what the provider says it charged, when it says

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

    def good(self):
        with self.lock:
            self.ok += 1
            self.backoff = 15.0
            self.last_ok = time.monotonic()

    def charge(self, usage):
        """Every answer is paid for, also one that turns out malformed."""
        with self.lock:
            self.tokens_in += getattr(usage, "prompt_tokens", 0) or 0
            self.tokens_out += getattr(usage, "completion_tokens", 0) or 0
            self.cost += float(getattr(usage, "cost", 0) or 0)


def _meta(p: dict) -> str:
    return (f"العنوان: {p['title']} {p.get('title_ar', '')} | الفنان: {p['artist']} | التاريخ: {p['date']} | "
            f"الأسلوب: {p.get('style', '')}")


def _picture(image: bytes) -> dict:
    return {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(image).decode()}}


def _ask(model: str, works: list[tuple[dict, bytes]], note: str = "", charge=None):
    """One painting: the prompt as it always was, one object back. Several: each numbered with its
    image, one array back in the same order (a request, not an image, is what free tiers count)."""
    if len(works) == 1:
        p, image = works[0]
        content = [_picture(image), {"type": "text", "text": f"{_meta(p)}\nصف هذه اللوحة وفق الصيغة المطلوبة.{note}"}]
    else:
        content = []
        for n, (p, image) in enumerate(works, 1):
            content += [{"type": "text", "text": f"لوحة {n}: {_meta(p)}"}, _picture(image)]
        content.append({"type": "text", "text": (
            f"هذه {len(works)} لوحات مستقلة. صف كل لوحة على حدة وفق الصيغة المطلوبة كاملةً وبالتفصيل نفسه كما لو "
            f"كانت وحدها (المشهد في ثلاث جمل وافية، وثلاثة عناصر أو أربعة في كل قائمة، وأربعة أشطر تماماً)، "
            f"دون أن تخلط بينها. "
            f"أجب بمصفوفة JSON فقط فيها {len(works)} كائنات بترتيب اللوحات، وأضف إلى كل كائن الحقل \"n\" برقم اللوحة.")})
    resp = client().with_options(max_retries=0, timeout=150 + 30 * len(works)).chat.completions.create(
        model=model, temperature=0.3, max_tokens=max(1100, get_settings().llm_min_tokens) + 900 * (len(works) - 1),
        messages=[{"role": "system", "content": PAINTING_SYSTEM}, {"role": "user", "content": content}])
    if charge:
        charge(resp.usage)
    text = resp.choices[0].message.content or ""
    try:
        answer = _extract_json(text)
    except ValueError:
        # one slip some hosts of the model make: the last list is left open before the closing brace
        answer = _extract_json(re.sub(r'"\s*\}\s*(?:```)?\s*$', '"]}', text))
    if len(works) == 1:
        return [answer[0] if isinstance(answer, list) and len(answer) == 1 else answer], resp.usage
    if not isinstance(answer, list) or len(answer) != len(works) or any(
            not isinstance(r, dict) or r.pop("n", n) != n for n, r in enumerate(answer, 1)):
        raise ValueError(f"expected {len(works)} numbered readings")
    return answer, resp.usage


def read_paintings(paintings: list[dict], cache_path: Path, models: dict[str, tuple] | None = None,
                   budget: dict[str, int] | None = None, max_usd: float = 0.0,
                   price: tuple[float, float] = (0.0, 0.0)) -> dict:
    """Read every painting not yet in cache_path; returns counts, throughput and tokens per model.
    `budget` caps the calls a model may make in this run (to leave some of a daily quota alone).
    On a paid endpoint `max_usd` stops the run when the spend reaches it: the larger of what the
    provider reports and tokens times `price` (USD per million in, out). A 402 (credit spent) or a
    refused key stops the run at once; nothing is retried and no painting is dropped for it.
    A model may be named with its provider ("google/gemma-4-31b-it"): the reading records the bare
    name, the same one the free endpoint used."""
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
    paces = {m: Pace(m, spec[0]) for m, spec in models.items()}
    batch = {m: spec[2] if len(spec) > 2 else 1 for m, spec in models.items()}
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

    # images arrive from each host at that host's pace (museums' CDNs: fast; Wikimedia Commons answers
    # 429 to a generic client above roughly one thumbnail every two seconds)
    by_host: dict[str, list[dict]] = {}
    for p in waiting:
        if (folder / f"{p['id']}.jpg").exists():
            todo.put((p, 0))
        else:
            by_host.setdefault(p["image"].split("/")[2], []).append(p)
    fetchers = []
    for host, works in by_host.items():
        n, gap = (1, 2.0) if "wikimedia" in host else (4, 0.1)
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

    def spent() -> float:
        return sum(max(pc.cost, (pc.tokens_in * price[0] + pc.tokens_out * price[1]) / 1e6) for pc in paces.values())

    def stop_all(why: str):
        log.warning("stopping the run: %s", why)
        state["stopped"] = why
        for pc in paces.values():
            pc.retired = True

    def work(model: str):
        pace, size = paces[model], batch.get(model, 1)
        while state["pending"] > 0 and not pace.retired:
            if max_usd and spent() >= max_usd:
                stop_all(f"spend cap reached: {spent():.3f} of {max_usd} USD")
                break
            try:
                works = [todo.get(timeout=3)]
            except queue.Empty:
                continue
            # a first reading shares its request with others; a painting asked again is asked alone
            while works[0][1] == 0 and len(works) < size:
                try:
                    nxt = todo.get_nowait()
                except queue.Empty:
                    break
                if nxt[1] == 0:
                    works.append(nxt)
                else:
                    todo.put(nxt)
                    break

            def back():
                for w in works:
                    todo.put(w)

            images = [(p, small_image(p, folder)) for p, _ in works]     # on disk since the fetch stage
            if not pace.wait():
                back()
                break
            with pace.lock:
                if model in budget:
                    if budget[model] <= 0:
                        pace.retired = True
                    budget[model] -= 1
            if pace.retired:
                back()
                break
            try:
                answers, usage = _ask(model, images, charge=pace.charge)
                problems = [validate(r) for r in answers]
                if len(works) == 1 and problems[0]:           # asked again once, told what was wrong
                    pace.wait()
                    answers, usage = _ask(model, images, f"\n(الإجابة السابقة ناقصة: {problems[0]}. أعد الكائن كاملاً.)", pace.charge)
                    problems = [validate(r) for r in answers]
                pace.good()
                for (p, attempts), r, problem in zip(works, answers, problems):
                    if problem:
                        pace.failed += 1
                        again(p, attempts + (len(works) == 1), f"malformed: {problem}")
                    else:
                        finish(p, r, model=model.split("/")[-1])
            except RateLimitError as e:
                body = getattr(getattr(e, "response", None), "text", "") or str(e)
                back()                                        # the model's limit, not the paintings' fault
                if "PerDay" in body:
                    log.warning("%s: daily quota used up, retired for this run", model)
                    pace.retired = True
                else:
                    m = re.search(r"retry in ([\d.]+)s", body)
                    log.info("%s: rate limit, resting %s s", model, m.group(1) if m else pace.backoff)
                    pace.pause(min(float(m.group(1)) + 1, 90) if m else None)
            except (APITimeoutError, APIConnectionError) as e:
                log.info("%s on %s: %s", model, works[0][0]["id"], type(e).__name__)
                pace.failed += 1
                pace.pause(10)
                for p, attempts in works:
                    again(p, attempts, "timeout")
            except APIStatusError as e:
                pace.failed += 1
                log.info("%s on %s: HTTP %s", model, works[0][0]["id"], e.status_code)
                if e.status_code in (401, 402, 403):          # credit or key limit spent, key refused
                    back()
                    stop_all(f"HTTP {e.status_code} from the provider")
                elif e.status_code >= 500:                    # "high demand": this thread waits a little;
                    back()                                    # the others keep trying, most get through
                    pace.busy()
                    time.sleep(6 + 6 * random.random())
                else:                                         # 400: an image or the prompt is refused
                    for p, attempts in works:
                        again(p, attempts + (len(works) == 1), f"refused: {e.status_code}")
            except Exception as e:  # noqa: BLE001 - no JSON, an empty answer: the paintings are never lost
                pace.failed += 1
                log.info("%s on %s: %s %s", model, works[0][0]["id"], type(e).__name__, str(e)[:100])
                for p, attempts in works:
                    again(p, attempts, f"no JSON: {str(e)[:80]}")

    threads = [threading.Thread(target=work, args=(m,), daemon=True, name=f"{m}-{i}")
               for m, spec in models.items() for i in range(spec[1])]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    out.close()
    drop.close()
    mins = (time.monotonic() - t0) / 60
    report = {"read": state["read"], "dropped": state["dropped"], "left": state["pending"] + state["no_image_yet"],
              "usd": round(spent(), 4), "stopped": state.get("stopped", ""), "minutes": round(mins, 1), "per_minute": round((state["read"] + state["dropped"]) / max(mins, 1e-9), 1),
              "models": {m: {"ok": pc.ok, "failed": pc.failed, "tokens_in": pc.tokens_in, "tokens_out": pc.tokens_out, "usd_reported": round(pc.cost, 4),
                             "retired": pc.retired} for m, pc in paces.items()}}
    log.info("reading done: %s", json.dumps(report))
    return report
