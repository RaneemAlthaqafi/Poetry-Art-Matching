"""Poetry & Art v2 API.

    uvicorn app.main:app --reload --port 8000
"""
from __future__ import annotations

import logging
import re
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from .config import get_settings
from .poetry.arabic import clean
from .poetry.library import get_library
from .poetry.reverence import MESSAGE as REVERENCE_MESSAGE, mentions_prophet
from .poetry.recordings import attach as with_recordings, featured as featured_recordings
from .poetry.samples import SAMPLES

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("api")

settings = get_settings()


def _warm_up():
    """Load the index, the embedding model and the TTS session before the first visitor needs them."""
    try:
        from .matching import embedder
        from .matching.engine import get_matcher
        get_matcher()
        embedder.embed_query("تهيئة")
        from .tts.recitation import get_reciter
        get_reciter()._load()
        log.info("warm-up done")
    except Exception as e:  # noqa: BLE001 - warm-up is best effort
        log.warning("warm-up skipped: %s", e)


@asynccontextmanager
async def lifespan(_app):
    threading.Thread(target=_warm_up, daemon=True).start()
    from . import voices
    voices.start_sweeper()
    yield


app = FastAPI(title="Poetry & Art", version="2.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"],
                   allow_headers=["*"])


def _lib():
    lib = get_library()
    if not lib.available:
        raise HTTPException(503, {"code": "no_library", "message": "مكتبة الشعر غير مبنية بعد"})
    return lib


# -- status -------------------------------------------------------------------------------------
@app.get("/api/status")
def status():
    try:
        from .matching.engine import get_matcher
        m = get_matcher()
        index = {"paintings": m.index.shown, "vlm_readings": m.index.vlm_readings}
    except FileNotFoundError:
        index = None
    lib = get_library()
    return {"library": lib.stats() if lib.available else None, "llm": settings.llm_enabled, "vlm_model": settings.vlm_model, "live_model": settings.rerank_model,
            "embed_model": settings.embed_model, "index": index,
            "voices": {"enabled": settings.voice_letters, "ttl_days": settings.voice_ttl_days,
                       "max_mb": settings.voice_max_mb}}


# -- poems (local library) ----------------------------------------------------------------------
@app.get("/api/samples")
def samples():
    """The selections: poems that have a recording from the archive, so a visitor meets the whole
    experience (poem, painting, a real voice); the built-in samples when there is no library."""
    try:
        picks = [p for p in featured_recordings(_lib())      # a withheld poem would show no painting
                 if not mentions_prophet(_poem_text(p["verses"], None), title=p["title"])]
        return picks or SAMPLES
    except HTTPException:
        return SAMPLES


@app.get("/api/eras")
def eras():
    return _lib().eras()


@app.get("/api/meters")
def meters():
    return _lib().meters()


@app.get("/api/poems/search")
def search(q: str = Query(min_length=2, max_length=100), where: str = Query("all", pattern="^(titles|verses|all)$")):
    return _lib().search(q, where)


@app.get("/api/poets/{poet_id}/poems")
def poet_poems(poet_id: int, page: int = Query(1, ge=1, le=1000)):
    return _lib().poet_poems(poet_id, page)


@app.get("/api/poems/random")
def random_poem(era_id: int | None = None, meter: str | None = None):
    poem = _lib().random_poem(era_id, meter)
    if poem is None:
        raise HTTPException(404, {"code": "not_found", "message": "لا توجد قصيدة بهذه الشروط"})
    return with_recordings(poem)


@app.get("/api/poems/{poem_id}")
def poem(poem_id: int):
    p = _lib().poem(poem_id)
    if p is None:
        raise HTTPException(404, {"code": "not_found", "message": "القصيدة غير موجودة"})
    return with_recordings(p)


# -- matching -----------------------------------------------------------------------------------
class MatchIn(BaseModel):
    verses: list[list[str]] | None = None
    text: str | None = Field(None, max_length=6000)
    title: str | None = Field(None, max_length=300)
    exclude: list[str] = []
    recent: list[str] = Field(default_factory=list, max_length=60)


def _poem_text(verses: list[list[str]] | None, text: str | None) -> str:
    if verses:
        return clean("\n".join(" ... ".join(h for h in v if h) for v in verses))[:6000]
    return clean(text or "").strip()


@app.post("/api/match")
def match(body: MatchIn):
    text = _poem_text(body.verses, body.text)
    if len(re.findall(r"[ء-ي]", text)) < 6:
        raise HTTPException(400, {"code": "empty_poem", "message": "اكتب بيتاً واحداً على الأقل"})
    if mentions_prophet(text, title=body.title):
        return {"withheld": True, "message": REVERENCE_MESSAGE}
    try:
        from .matching.engine import get_matcher
        return get_matcher().match(text, exclude=set(body.exclude), recent=set(body.recent))
    except FileNotFoundError as e:
        raise HTTPException(503, {"code": "no_index", "message": str(e)})


@app.get("/api/paintings/{painting_id}")
def painting(painting_id: str):
    """One painting by id, for a shared letter. Hidden paintings stay hidden."""
    try:
        from .matching.engine import Matcher, get_matcher
        idx = get_matcher().index
    except FileNotFoundError as e:
        raise HTTPException(503, {"code": "no_index", "message": str(e)})
    i = idx.by_id.get(painting_id)
    if i is None or idx.hidden[i]:
        raise HTTPException(404, {"code": "not_found", "message": "اللوحة غير موجودة"})
    return Matcher._public(idx.paintings[i], 0.0)


@app.get("/api/paintings/{painting_id}/image.jpg")
def painting_image(painting_id: str):
    """The painting's image from our own origin, so the gift video can draw it on a canvas
    (Wikimedia's redirects carry no CORS header). Only the index's own URL is ever fetched."""
    if not re.fullmatch(r"[\w-]{1,40}", painting_id):
        raise HTTPException(404)
    path = settings.cache_dir / "images" / f"{painting_id}.jpg"
    if not path.exists():
        from .matching.engine import get_matcher
        idx = get_matcher().index
        i = idx.by_id.get(painting_id)
        if i is None or idx.hidden[i]:
            raise HTTPException(404)
        import httpx
        url = idx.paintings[i].get("image")
        try:
            r = httpx.get(url, follow_redirects=True, timeout=20,
                          headers={"User-Agent": settings.http_user_agent})
            r.raise_for_status()
        except httpx.HTTPError:
            raise HTTPException(502, {"code": "image_failed", "message": "تعذر جلب صورة اللوحة"})
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(r.content)
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=604800"})


# -- voices for letters (encrypted in the browser; see app/voices.py) -----------------------------
@app.post("/api/voices", status_code=201)
async def voice_upload(request: Request):
    from . import voices
    limit = settings.voice_max_mb * 1024 * 1024
    if int(request.headers.get("content-length") or 0) > limit:
        raise HTTPException(413, {"code": "too_large", "message": f"التسجيل أكبر من {settings.voice_max_mb} ميغابايت"})
    data = await request.body()
    try:
        # behind nginx the address comes in X-Real-IP; the API itself is never exposed directly
        client = request.headers.get("x-real-ip") or (request.client.host if request.client else "?")
        return voices.save(data, client)
    except voices.VoiceError as e:
        raise HTTPException(e.status, {"code": e.code, "message": e.message})


@app.get("/api/voices/{vid}")
def voice_get(vid: str):
    from . import voices
    found = voices.path_for(vid)
    if not found:
        raise HTTPException(404, {"code": "gone", "message": "انتهت مدة حفظ التسجيل أو حذفه صاحبه"})
    path, expires = found
    return FileResponse(path, media_type="application/octet-stream",
                        headers={"Cache-Control": "private, max-age=3600", "X-Robots-Tag": "noindex",
                                 "X-Expires": str(expires)})


@app.delete("/api/voices/{vid}", status_code=204)
def voice_delete(vid: str, x_delete_token: str = Header("")):
    from . import voices
    if not voices.delete(vid, x_delete_token):
        raise HTTPException(404, {"code": "not_found", "message": "التسجيل غير موجود"})
    return Response(status_code=204)


# -- recitation ---------------------------------------------------------------------------------
class ReciteIn(BaseModel):
    verses: list[list[str]] | None = None
    text: str | None = Field(None, max_length=6000)
    speed: float | None = Field(None, ge=0.6, le=1.4)


@app.post("/api/recite")
def recite(body: ReciteIn):
    verses = body.verses or [[ln] for ln in (body.text or "").splitlines() if ln.strip()]
    verses = [[clean(h) for h in v] for v in verses if any(h.strip() for h in v)][:60]
    if not verses:
        raise HTTPException(400, {"code": "empty_poem", "message": "لا يوجد نص لإلقائه"})

    from .tts.recitation import get_reciter
    try:
        key, segs = get_reciter().recite(verses, body.speed)
    except ValueError as e:
        raise HTTPException(400, {"code": "tts_failed", "message": str(e)})
    return {"audio_url": f"/api/audio/{key}.wav", "segments": [s.__dict__ for s in segs]}


@app.get("/api/audio/{key}.wav")
def audio(key: str):
    if not re.fullmatch(r"[0-9a-f]{24}", key):
        raise HTTPException(404)
    from .tts.recitation import get_reciter
    path = get_reciter().audio_path(key)
    if not path.exists():
        raise HTTPException(404)
    return FileResponse(path, media_type="audio/wav", headers={"Cache-Control": "public, max-age=86400"})
