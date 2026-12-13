"""Poetry & Art v2 API.

    uvicorn app.main:app --reload --port 8000
"""
from __future__ import annotations

import logging
import re
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .config import get_settings
from .poetry.aldiwan import AldiwanError, get_aldiwan, normalize_summary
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
    yield


app = FastAPI(title="Poetry & Art", version="2.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"],
                   allow_headers=["*"])


def _aldiwan_call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except AldiwanError as e:
        raise HTTPException(e.status if e.status < 500 else 502, {"code": e.code, "message": e.message})


# -- status -------------------------------------------------------------------------------------
@app.get("/api/status")
def status():
    try:
        from .matching.engine import get_matcher
        m = get_matcher()
        index = {"paintings": len(m.index), "vlm_readings": m.index.vlm_readings}
    except FileNotFoundError:
        index = None
    return {"aldiwan": get_aldiwan().enabled, "llm": settings.llm_enabled, "vlm_model": settings.vlm_model, "live_model": settings.rerank_model,
            "embed_model": settings.embed_model, "index": index}


# -- poems (Aldiwan) ----------------------------------------------------------------------------
@app.get("/api/samples")
def samples():
    return SAMPLES


@app.get("/api/eras")
def eras():
    return _aldiwan_call(get_aldiwan().eras)


@app.get("/api/meters")
def meters():
    return _aldiwan_call(get_aldiwan().meters)


@app.get("/api/poems/search")
def search(q: str = Query(min_length=2, max_length=100), where: str = Query("all", pattern="^(titles|verses|all)$")):
    data = _aldiwan_call(get_aldiwan().search, q, where)["data"]
    return {"poems": [normalize_summary(p) for p in data.get("poems", [])],
            "poets": [{"id": p["id"], "name": p["name"], "era": (p.get("era") or {}).get("name") or ""}
                      for p in data.get("poets", [])]}


@app.get("/api/poets/{poet_id}/poems")
def poet_poems(poet_id: int, page: int = Query(1, ge=1, le=1000)):
    d = _aldiwan_call(get_aldiwan().poet_poems, poet_id, page)
    return {"poems": [normalize_summary(p) for p in d["data"]], "meta": d.get("meta", {})}


@app.get("/api/poems/random")
def random_poem(era_id: int | None = None, meter: str | None = None):
    summary = _aldiwan_call(get_aldiwan().random_poem_summary, era_id, meter)
    return _aldiwan_call(get_aldiwan().poem, summary["id"])


@app.get("/api/poems/{poem_id}")
def poem(poem_id: int):
    return _aldiwan_call(get_aldiwan().poem, poem_id)


@app.get("/api/quota")
def quota():
    return get_aldiwan().last_quota


# -- matching -----------------------------------------------------------------------------------
class MatchIn(BaseModel):
    verses: list[list[str]] | None = None
    text: str | None = Field(None, max_length=6000)
    exclude: list[str] = []


def _poem_text(verses: list[list[str]] | None, text: str | None) -> str:
    if verses:
        return "\n".join(" ... ".join(h for h in v if h) for v in verses)[:6000]
    return (text or "").strip()


@app.post("/api/match")
def match(body: MatchIn):
    text = _poem_text(body.verses, body.text)
    if len(re.findall(r"[ء-ي]", text)) < 6:
        raise HTTPException(400, {"code": "empty_poem", "message": "اكتب بيتاً واحداً على الأقل"})
    try:
        from .matching.engine import get_matcher
        return get_matcher().match(text, exclude=set(body.exclude))
    except FileNotFoundError as e:
        raise HTTPException(503, {"code": "no_index", "message": str(e)})


# -- recitation ---------------------------------------------------------------------------------
class ReciteIn(BaseModel):
    verses: list[list[str]] | None = None
    text: str | None = Field(None, max_length=6000)
    speed: float | None = Field(None, ge=0.6, le=1.4)
    poet: str | None = Field(None, max_length=200)


@app.post("/api/recite")
def recite(body: ReciteIn):
    verses = body.verses or [[ln] for ln in (body.text or "").splitlines() if ln.strip()]
    verses = [v for v in verses if any(h.strip() for h in v)][:60]
    if not verses:
        raise HTTPException(400, {"code": "empty_poem", "message": "لا يوجد نص لإلقائه"})

    if settings.tts_engine == "gemini":
        from .tts.gemini_tts import TTSUnavailable, get_gemini_reciter
        g = get_gemini_reciter()
        if g.available:
            mood, emotions = None, None
            try:  # the reading the match already made (cached), so the voice carries the poem's feeling
                from .matching.readings import poem_reading
                r = poem_reading(_poem_text(verses, None))
                mood, emotions = r.get("mood"), r.get("emotions")
            except Exception as e:  # noqa: BLE001 - a missing mood only makes the note plainer
                log.warning("no poem reading for recitation: %s", e)
            try:
                from .poetry.gender import poet_is_woman
                woman = poet_is_woman(body.poet)  # a woman's poem in a woman's voice
                key, segs = g.recite(verses, body.speed, mood, emotions, woman)
                return {"audio_url": f"/api/audio/{key}.wav", "segments": [s.__dict__ for s in segs],
                        "engine": "gemini"}
            except TTSUnavailable as e:
                log.warning("Gemini TTS unavailable, using tiny-voca: %s", e)

    from .tts.recitation import get_reciter
    try:
        key, segs = get_reciter().recite(verses, body.speed)
    except ValueError as e:
        raise HTTPException(400, {"code": "tts_failed", "message": str(e)})
    return {"audio_url": f"/api/audio/{key}.wav", "segments": [s.__dict__ for s in segs], "engine": "tiny-voca"}


@app.get("/api/audio/{key}.wav")
def audio(key: str):
    if not re.fullmatch(r"[0-9a-f]{24}", key):
        raise HTTPException(404)
    from .tts.recitation import get_reciter
    path = get_reciter().audio_path(key)
    if not path.exists():
        raise HTTPException(404)
    return FileResponse(path, media_type="audio/wav", headers={"Cache-Control": "public, max-age=86400"})
