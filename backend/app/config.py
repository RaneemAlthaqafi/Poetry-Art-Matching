"""Central settings, read from environment variables or backend/.env."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", env_file_encoding="utf-8", extra="ignore")

    # --- storage -------------------------------------------------------------------------------
    data_dir: Path = BACKEND_DIR / "data"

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
    # gemini: Gemini TTS on the AI Studio key (free tier), directed to recite with feeling; falls
    # back to tiny-voca when the key is missing or the quota is spent. tiny: tiny-voca only.
    tts_engine: str = "tiny"
    gemini_tts_model: str = "gemini-3.1-flash-tts-preview"
    gemini_tts_voice: str = "Charon"   # deep and resonant; others: Orus, Alnilam, Algenib, Gacrux
    gemini_tts_voice_female: str = "Kore"  # for poems by women poets
    # each model has its own free daily quota (10 requests), so a second model doubles it
    gemini_tts_fallback_models: list[str] = ["gemini-2.5-flash-preview-tts"]
    tts_repo: str = "oddadmix/tiny-voca-arabic"
    # tiny-voca has one voice; these shape it. pitch_hz: median pitch; formant < 1 gives a larger,
    # deeper vocal tract (a man's voice, not a woman's voice pushed down); range: intonation.
    tts_voice_male: dict = {"pitch_hz": 104, "formant": 0.80, "speed": 0.80, "range": 1.35}
    tts_voice_female: dict = {"pitch_hz": 215, "formant": 1.0, "speed": 0.86, "range": 1.25}
    tts_reverb: float = 0.16       # light hall echo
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
