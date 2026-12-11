"""Central configuration loaded from environment variables / backend/.env.

Secrets live only on the backend. Nothing here is ever sent to the browser.
"""
import os
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
except ImportError:  # dotenv is optional
    pass

BASE_DIR = Path(__file__).resolve().parent.parent


def _bool(name: str, default: str = "0") -> bool:
    return os.getenv(name, default).strip().lower() in ("1", "true", "yes", "on")


class Config:
    PRODUCT_NAME = "AI Voice Assisstant For Automated Customer Support Using Intelligent Decision Making"
    ENV: str = os.getenv("APP_ENV", "development")  # development | production | test

    DATABASE_PATH: str = os.getenv("DATABASE_PATH", str(BASE_DIR / "data" / "jazz_support.db"))
    VECTOR_DIR: str = os.getenv("VECTOR_DIR", str(BASE_DIR / "data" / "vectors"))
    BACKUP_DIR: str = os.getenv("BACKUP_DIR", str(BASE_DIR / "data" / "backups"))

    SECRET_KEY: str = os.getenv("SECRET_KEY", "dev-only-secret-change-me")
    SESSION_HOURS: int = int(os.getenv("SESSION_HOURS", "12"))
    SESSION_IDLE_MINUTES: int = int(os.getenv("SESSION_IDLE_MINUTES", "120"))
    COOKIE_SECURE: bool = _bool("COOKIE_SECURE", "0")

    # Initial privileged accounts (provisioned, never self-registered)
    ADMIN_PHONE: str = os.getenv("ADMIN_PHONE", "03000000001")
    ADMIN_PASSWORD: str = os.getenv("ADMIN_PASSWORD", "")
    ADMIN_NAME: str = os.getenv("ADMIN_NAME", "Platform Administrator")

    # ---- AI providers (all free tiers / local; none mandatory) ----
    GROQ_API_KEY: str = os.getenv("GROQ_API_KEY", "")
    GROQ_BASE_URL: str = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1")
    GROQ_LLM_MODEL: str = os.getenv("GROQ_LLM_MODEL", "openai/gpt-oss-20b")
    GROQ_STT_MODEL: str = os.getenv("GROQ_STT_MODEL", "whisper-large-v3-turbo")
    OLLAMA_URL: str = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
    OLLAMA_MODEL: str = os.getenv("OLLAMA_MODEL", "")  # empty = Ollama disabled
    LLM_PROVIDER: str = os.getenv("LLM_PROVIDER", "auto")  # auto | groq | ollama | none
    LLM_TIMEOUT: float = float(os.getenv("LLM_TIMEOUT", "12"))

    TTS_PROVIDER: str = os.getenv("TTS_PROVIDER", "edge")  # edge | browser
    TTS_VOICE_EN: str = os.getenv("TTS_VOICE_EN", "en-US-JennyNeural")
    TTS_VOICE_UR: str = os.getenv("TTS_VOICE_UR", "ur-PK-UzmaNeural")
    TTS_TIMEOUT: float = float(os.getenv("TTS_TIMEOUT", "10"))

    EMBEDDING_MODEL: str = os.getenv("EMBEDDING_MODEL", "intfloat/multilingual-e5-small")
    EMBEDDINGS_BACKEND: str = os.getenv("EMBEDDINGS_BACKEND", "sentence-transformers")  # or "tfidf"
    # Calibrated on evaluation/datasets/retrieval.json (see docs/AI_MODELS.md): answer if score >= MIN_SCORE,
    # or score >= LOW_SCORE with a top-1 vs top-2 margin >= MIN_MARGIN.
    RETRIEVAL_MIN_SCORE: float = float(os.getenv("RETRIEVAL_MIN_SCORE", "0.86"))
    RETRIEVAL_LOW_SCORE: float = float(os.getenv("RETRIEVAL_LOW_SCORE", "0.78"))
    RETRIEVAL_MIN_MARGIN: float = float(os.getenv("RETRIEVAL_MIN_MARGIN", "0.02"))

    MAX_AUDIO_BYTES: int = int(os.getenv("MAX_AUDIO_BYTES", str(8 * 1024 * 1024)))
    MAX_UPLOAD_BYTES: int = int(os.getenv("MAX_UPLOAD_BYTES", str(2 * 1024 * 1024)))

    CORS_ORIGINS: list[str] = [o for o in os.getenv(
        "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o]

    # Business rules
    QUOTE_TTL_SECONDS: int = int(os.getenv("QUOTE_TTL_SECONDS", "300"))
    TROUBLESHOOT_ESCALATE_AFTER: int = int(os.getenv("TROUBLESHOOT_ESCALATE_AFTER", "2"))
    AGENT_MAX_ACTIVE_TICKETS: int = int(os.getenv("AGENT_MAX_ACTIVE_TICKETS", "5"))
    LOGIN_MAX_ATTEMPTS: int = int(os.getenv("LOGIN_MAX_ATTEMPTS", "5"))
    LOGIN_LOCK_MINUTES: int = int(os.getenv("LOGIN_LOCK_MINUTES", "15"))

    @property
    def is_production(self) -> bool:
        return self.ENV == "production"


config = Config()
