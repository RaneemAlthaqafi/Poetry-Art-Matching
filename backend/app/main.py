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
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field

from .config import get_settings
from .explain import explain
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
        m = get_matcher()
        embedder.embed_query("تهيئة")
        # the ~100 motif labels the match reason compares against: embedded now, not by a visitor
        embedder.embed_motifs(sorted({x for p in m.index.paintings for x in (p.get("reading") or {}).get("motifs_ar") or []
                                      if isinstance(x, str)}))
        from .tts.recitation import get_reciter
        get_reciter()._load()
        log.info("warm-up done")
        from .matching import ready
        ready.start(_surprise)
    except Exception as e:  # noqa: BLE001 - warm-up is best effort
        log.warning("warm-up skipped: %s", e)


@asynccontextmanager
async def lifespan(_app):
    threading.Thread(target=_warm_up, daemon=True).start()
    from . import voices
    voices.start_sweeper()
    from . import wall
    wall.start_sweeper()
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
                       "max_mb": settings.voice_max_mb},
            "wall": settings.wall}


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


def _surprise():
    """A random poem to prepare ahead (matching/ready.py): its id and the text /api/match will see."""
    p = _lib().random_poem()
    text = _poem_text(p["verses"], None) if p else ""
    return None if not text or mentions_prophet(text, title=p["title"]) else (p["id"], text)


@app.get("/api/poems/random")
def random_poem(era_id: int | None = None, meter: str | None = None):
    poem = None
    if era_id is None and meter is None:        # one whose painting is ready, so nobody waits for it
        from .matching import ready
        pid = ready.pick()
        poem = _lib().poem(pid) if pid is not None else None
    poem = poem or _lib().random_poem(era_id, meter)
    if poem is None:
        raise HTTPException(404, {"code": "not_found", "message": "لا توجد قصيدة بهذه الشروط"})
    return with_recordings(poem)


@app.get("/api/poems/{poem_id}")
def poem(poem_id: int):
    p = _lib().poem(poem_id)
    if p is None:
        raise HTTPException(404, {"code": "not_found", "message": "القصيدة غير موجودة"})
    return with_recordings(p)


@app.get("/api/poems/{poem_id}/explain")
def poem_explain(poem_id: int, response: Response):
    """What the classical commentators say of the poem's hard words and its occasion; often nothing."""
    p = _lib().poem(poem_id)
    if p is None:
        raise HTTPException(404, {"code": "not_found", "message": "القصيدة غير موجودة"})
    response.headers["Cache-Control"] = "public, max-age=3600"
    return explain(p["verses"], p["poet"])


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
        result = get_matcher().match(text, exclude=set(body.exclude), recent=set(body.recent))
        from . import images
        images.warm(result["painting"]["id"], (960, 1600, 480))   # the stage, a phone or full screen
        for alt in result["alternatives"]:
            images.warm(alt["id"], (480,))                       # the strip of nearby paintings
        return result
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
    from . import images
    try:
        path = images.source(painting_id)
    except images.NotFound:
        raise HTTPException(404)
    except images.FetchFailed:
        raise HTTPException(502, {"code": "image_failed", "message": "تعذر جلب صورة اللوحة"})
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=604800"})


@app.get("/api/paintings/{painting_id}/w{width}.webp")
def painting_variant(painting_id: str, width: int):
    """The painting resized for the page (480, 960 or 1600 px wide, WebP), made once and kept:
    one origin, no Wikimedia redirects, a fraction of the bytes. A painting's image never changes."""
    from . import images
    if width not in images.WIDTHS:
        raise HTTPException(404)
    try:
        path = images.variant(painting_id, width)
    except images.NotFound:
        raise HTTPException(404)
    except images.FetchFailed:
        raise HTTPException(502, {"code": "image_failed", "message": "تعذر جلب صورة اللوحة"})
    return FileResponse(path, media_type="image/webp",
                        headers={"Cache-Control": "public, max-age=31536000, immutable"})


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


# -- private letters behind short links (encrypted in the browser; see app/letters.py) --------------
@app.put("/api/letters/{lid}", status_code=204)
async def letter_save(lid: str, request: Request, x_write_token: str = Header("")):
    from . import letters
    if int(request.headers.get("content-length") or letters.MAX_BYTES + 1) > letters.MAX_BYTES:
        raise HTTPException(413, {"code": "too_large", "message": "الرسالة أطول من أن تُحفظ"})
    try:
        letters.save(lid, await request.body(), x_write_token, _client(request))
    except letters.LetterError as e:
        raise HTTPException(e.status, {"code": e.code, "message": "تعذّر حفظ الرسالة"})
    return Response(status_code=204)


@app.get("/api/letters/{lid}")
def letter_get(lid: str):
    from . import letters
    body = letters.read(lid)
    if body is None:
        raise HTTPException(404, {"code": "gone", "message": "الرسالة غير موجودة"})
    return Response(body, media_type="application/octet-stream", headers={"Cache-Control": "no-store", **NOINDEX})


@app.delete("/api/letters/{lid}", status_code=204)
def letter_delete(lid: str, x_write_token: str = Header("")):
    from . import letters
    if not letters.delete(lid, x_write_token):
        raise HTTPException(404, {"code": "not_found", "message": "الرسالة غير موجودة"})
    return Response(status_code=204)


# -- public dedications (opt-in, stored as written; see app/wall.py) ------------------------------
NOINDEX = {"X-Robots-Tag": "noindex, nofollow"}     # people's names: never in a search engine


def _client(request: Request) -> str:
    # behind nginx the address comes in X-Real-IP; the API itself is never exposed directly
    return request.headers.get("x-real-ip") or (request.client.host if request.client else "?")


def _painting_shown(painting_id: str) -> bool:
    try:
        from .matching.engine import get_matcher
        idx = get_matcher().index
    except FileNotFoundError:
        return False
    i = idx.by_id.get(painting_id)
    return i is not None and not idx.hidden[i]


def _wall_error(e) -> HTTPException:
    return HTTPException(e.status, {"code": e.code, "message": e.message})


class DedicationIn(BaseModel):
    to: str = Field(max_length=200)                   # a first name alone, or a handle (then to_kind and to_platform)
    to_kind: str = Field("name", pattern="^(name|handle)$")
    to_platform: str = Field("", max_length=20)
    sender: str = Field("", max_length=200, alias="from")
    message: str = Field("", max_length=1000)
    kind: str = Field("poem", pattern="^(poem|own)$")
    poem_id: int | None = None                        # a library poem: its verses are read from the library
    verse_ids: list[int] | None = Field(None, max_length=60)
    verses: list[list[str]] | None = Field(None, max_length=60)
    title: str = Field("", max_length=300)
    poet: str = Field("", max_length=300)
    painting: str | None = Field(None, max_length=40)
    seal: str = Field("", max_length=4)
    recite: bool = True
    voice_marks: list[float] = Field(default_factory=list, max_length=60)


@app.post("/api/wall", status_code=201)
def wall_publish(body: DedicationIn, request: Request):
    from . import wall
    poem = None
    if body.poem_id is not None:
        lib = get_library()
        poem = lib.poem(body.poem_id) if lib.available else None
    try:
        out = wall.publish(body.model_dump(by_alias=True), _client(request), poem=poem, painting_ok=_painting_shown)
    except wall.WallError as e:
        raise _wall_error(e)
    return JSONResponse(out, status_code=201, headers=NOINDEX)


@app.get("/api/wall")
def wall_browse(q: str = Query("", max_length=200), before: int | None = Query(None, ge=1),
                kind: str = Query("", pattern="^(name|handle)?$"), platform: str = Query("", max_length=20)):
    """kind=name: by first name. kind=handle with platform: by handle. Neither: any word of the recipient."""
    from . import wall
    if not settings.wall:
        return JSONResponse({"items": [], "next": None, "total": 0}, headers=NOINDEX)
    try:
        found = wall.browse(q, before, kind=kind, platform=platform)
    except wall.WallError as e:
        raise _wall_error(e)
    return JSONResponse(found, headers={**NOINDEX, "Cache-Control": "no-store"})


@app.get("/api/wall/{pid}")
def wall_get(pid: str):
    from . import wall
    d = wall.get(pid) if settings.wall else None
    if d is None:
        raise HTTPException(404, {"code": "gone", "message": "هذا الإهداء غير موجود: حذفه صاحبه أو حُجب للمراجعة"})
    return JSONResponse(d, headers={**NOINDEX, "Cache-Control": "no-store"})


@app.put("/api/wall/{pid}/voice")
async def wall_voice_put(pid: str, request: Request, x_delete_token: str = Header("")):
    from . import wall
    limit = settings.voice_max_mb * 1024 * 1024
    if int(request.headers.get("content-length") or 0) > limit:
        raise HTTPException(413, {"code": "too_large", "message": f"التسجيل أكبر من {settings.voice_max_mb} ميغابايت"})
    data = await request.body()
    try:
        return JSONResponse(wall.add_voice(pid, x_delete_token, data, request.headers.get("content-type") or ""), headers=NOINDEX)
    except wall.WallError as e:
        raise _wall_error(e)


@app.get("/api/wall/{pid}/voice")
def wall_voice_get(pid: str):
    from . import wall
    found = wall.voice(pid) if settings.wall else None
    if not found:
        raise HTTPException(404, {"code": "gone", "message": "انتهت مدة حفظ التسجيل أو حذفه صاحبه"})
    path, media_type = found
    return FileResponse(path, media_type=media_type, headers={
        **NOINDEX, "Cache-Control": "public, max-age=3600", "X-Content-Type-Options": "nosniff",
        "Content-Disposition": "inline", "Content-Security-Policy": "default-src 'none'"})


@app.post("/api/wall/{pid}/report")
def wall_report(pid: str, request: Request):
    from . import wall
    try:
        return JSONResponse(wall.report(pid, _client(request)), headers=NOINDEX)
    except wall.WallError as e:
        raise _wall_error(e)


@app.delete("/api/wall/{pid}", status_code=204)
def wall_delete(pid: str, x_delete_token: str = Header("")):
    from . import wall
    if not wall.delete(pid, x_delete_token):
        raise HTTPException(404, {"code": "not_found", "message": "الإهداء غير موجود أو رابط الحذف غير صحيح"})
    return Response(status_code=204)


def _admin(token: str):
    import hmac
    # closed unless ADMIN_TOKEN is set; a wrong token looks like a page that does not exist
    if not settings.admin_token or not hmac.compare_digest(settings.admin_token.encode(), (token or "").encode()):
        raise HTTPException(404)


@app.get("/api/admin/wall")
def wall_admin_list(status: str = Query("hidden", pattern="^(hidden|live|approved|reported)$"), x_admin_token: str = Header("")):
    from . import wall
    _admin(x_admin_token)
    return JSONResponse(wall.review(None if status == "reported" else status), headers={**NOINDEX, "Cache-Control": "no-store"})


@app.post("/api/admin/wall/{pid}/{action}")
def wall_admin_act(pid: str, action: str, x_admin_token: str = Header("")):
    from . import wall
    _admin(x_admin_token)
    if action not in ("remove", "hide", "restore"):
        raise HTTPException(404)
    if not wall.moderate(pid, action):
        raise HTTPException(404, {"code": "not_found", "message": "الإهداء غير موجود"})
    return {"ok": True, "action": action}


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
