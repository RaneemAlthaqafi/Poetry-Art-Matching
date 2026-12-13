"""Central settings, read from environment variables or backend/.env."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", env_file_encoding="utf-8", extra="ignore")

    # --- storage -------------------------------------------------------------------------------
    data_dir: Path = BACKEND_DIR / "data"

    # --- LLM / VLM (any OpenAI-compatible endpoint: OpenRouter, DashScope, vLLM, Ollama...) -----
    llm_base_url: str = "https://openrouter.ai/api/v1"
    llm_api_key: str = ""
    # Vision model used offline to describe each painting and online to rerank the top candidates.
    vlm_model: str = "qwen/qwen3-vl-8b-instruct"
    # Text model used to turn a poem into a visual reading (mood, scene, colours, symbols).
    text_llm_model: str = "qwen/qwen3-vl-8b-instruct"
    llm_timeout: float = 60.0

    # --- embeddings ------------------------------------------------------------------------------
    embed_model: str = "Qwen/Qwen3-Embedding-0.6B"

    # --- matching --------------------------------------------------------------------------------
    retrieve_k: int = 24          # candidates from vector search
    rerank_k: int = 6             # candidates shown to the VLM for the final choice
    use_poem_reading: bool = True  # LLM rewrites the poem as a visual reading before embedding
    use_vlm_rerank: bool = True    # VLM looks at the top candidates and picks the best fit

    # --- poetry source ---------------------------------------------------------------------------
    # Official API: create a key at https://developers.aldiwan.net (free plan: 10 full poems/day)
    aldiwan_api_url: str = "https://api.aldiwan.net/v1"
    aldiwan_api_key: str = ""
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
    def index_dir(self) -> Path:
        return self.data_dir / "index"

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache"


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    for d in (s.data_dir, s.index_dir, s.cache_dir, s.cache_dir / "audio", s.cache_dir / "poems"):
        d.mkdir(parents=True, exist_ok=True)
    return s
