"""Central settings, read from environment variables or backend/.env."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", env_file_encoding="utf-8", extra="ignore")

    # --- storage -------------------------------------------------------------------------------
    data_dir: Path = BACKEND_DIR / "data"
    index_name: str = "index"        # folder under data/ holding the painting index (an older one to compare)

    # --- LLM / VLM (any OpenAI-compatible endpoint) -----------------------------------------------
    # Default: Gemma 4 31B on Google AI Studio's free tier (key: https://aistudio.google.com/apikey).
    llm_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai/"
    llm_api_key: str = ""
    # Offline, once per painting (quality first): describes each painting.
    vlm_model: str = "gemma-4-31b-it"
    # Online, per visitor (speed first, ~5 s): poem -> imagined painting, and the visual rerank.
    text_llm_model: str = "gemini-3.5-flash-lite"
    rerank_model: str = "gemini-3.5-flash-lite"
    llm_timeout: float = 90.0
    llm_rpm: int = 0                 # requests/minute cap (0 = none); set it to stay inside free tiers
    llm_inline_images: bool = True   # send images as base64 (works with every endpoint)
    llm_min_tokens: int = 4000       # output budget floor: Gemma 4 writes a <thought> block first

    # --- embeddings ------------------------------------------------------------------------------
    embed_model: str = "Qwen/Qwen3-Embedding-0.6B"
    embed_concurrency: int = 2       # live encodes at once per worker process; the rest wait their turn

    # --- matching --------------------------------------------------------------------------------
    retrieve_k: int = 24          # candidates from vector search
    rerank_k: int = 6             # candidates shown to the VLM for the final choice
    # weights of the painting's three views (reading, Arabic verses, motifs) against the poem
    view_weights: list[float] = [0.7, 0.3, 0.0]
    # the LLM reading of the poem leads; the raw poem still counts (scripts/eval_judge.py: 0.8 beat 0.5,
    # judged 1-5 by two VLMs on 70 poems of ten genres, and spread the picks over more paintings)
    reading_weight: float = 0.8
    tag_weight: float = 1.0          # bonus for labels the poem and painting share
    tag_cap: float = 0.05            # ...capped in total, so broad labels cannot stack (see engine.scores)
    hub_weight: float = 0.75         # CSLS: hubs step back, nothing is lifted (scripts/hubness.py)
    recent_penalty: float = 0.01     # paintings this visitor saw lately: a tie-break only (median top-1/top-2 gap is 0.012)
    horse_penalty: float = 0.06      # horse and rider paintings, unless the poem speaks of horses or battle
    contradiction_penalty: float = 0.06  # painting mood/genre contradicting the poem's (scoring.py)
    register_bonus: float = 0.0          # shared mood/genre register: no gain over shared labels, off
    hide_religious_art: bool = True   # scenes of prophets, Christ, saints: see engine.py
    # Live LLM steps. Off by default: free quotas run out under load, and the local match does not
    # need them. When on, they fail fast on a quota error and the local result is used.
    use_poem_reading: bool = True   # LLM rewrites the poem as a visual reading (cached, falls back to local)
    poem_reading_timeout: float = 4.0
    # letters in the sender's own voice: stored encrypted (the key never reaches us), then deleted
    voice_letters: bool = True
    voice_ttl_days: int = 30
    voice_max_mb: int = 8
    voice_store_mb: int = 2048
    audio_cache_mb: int = 6144       # recitations kept on disk; the least recently heard go first
    voice_uploads_per_hour: int = 20
    # public dedications (app/wall.py): opt-in at gift time, stored in data/wall, removable by their sender
    wall: bool = True                # false: nothing new is published and the page shows nothing
    wall_posts_per_hour: int = 5     # per visitor
    wall_posts_per_day: int = 20
    wall_daily_cap: int = 3000       # all visitors together: a flood cannot fill the disk
    wall_reports_per_hour: int = 20
    wall_report_threshold: int = 3   # different readers reporting one dedication hide it until reviewed
    admin_token: str = ""            # ADMIN_TOKEN: opens /api/admin/wall (review, hide, restore, remove); empty = closed
    use_vlm_rerank: bool = False    # VLM looks at the top candidates and picks the best fit

    # --- poetry library ----------------------------------------------------------------------------
    # Built once by `python -m app.poetry.build_library` from the Ashaar dataset (local, no quotas).
    library_file: str = "library.db"
    http_user_agent: str = "PoetryArtMatching/2.0 (+https://github.com/RaneemAlthaqafi/Poetry-Art-Matching)"

    # --- TTS -------------------------------------------------------------------------------------
    tts_repo: str = "oddadmix/tiny-voca-arabic"
    tts_speed: float = 0.92        # a little slower than conversation suits recitation
    tts_pitch_range: float = 1.15  # a little more melodic
    tts_threads: int = 2

    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    @property
    def llm_enabled(self) -> bool:
        return bool(self.llm_api_key)

    @property
    def library_path(self) -> Path:
        return self.data_dir / self.library_file

    @property
    def index_dir(self) -> Path:
        return self.data_dir / self.index_name

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache"


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    for d in (s.data_dir, s.index_dir, s.cache_dir, s.cache_dir / "audio", s.cache_dir / "poems"):
        d.mkdir(parents=True, exist_ok=True)
    return s
