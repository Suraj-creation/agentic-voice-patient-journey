from functools import lru_cache
from typing import Literal
from urllib.parse import quote_plus

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env file."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    APP_NAME: str = "Patient Journey Management System"
    ENVIRONMENT: Literal["development", "test", "production"] = "development"
    LOG_LEVEL: str = "INFO"
    VERCEL: bool = False
    CRON_SECRET: str = ""
    API_V1_PREFIX: str = "/api/v1"
    CORS_ORIGINS: str = "http://localhost:5173"

    # Security / JWT
    JWT_SECRET_KEY: str = "dev-only-insecure-secret-change-before-production-32chars"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30

    # AI Orchestration & Provider Abstraction
    LLM_PROVIDER: Literal["mock", "gemini", "azure_openai", "openai"] = "mock"
    GEMINI_API_KEY: str = ""
    GEMINI_CHAT_MODEL: str = "gemini-2.5-flash"
    AZURE_OPENAI_ENDPOINT: str = ""
    AZURE_OPENAI_API_KEY: str = ""
    AZURE_OPENAI_DEPLOYMENT: str = "gpt-4.1-mini"
    AZURE_OPENAI_API_VERSION: str = "2025-04-01-preview"
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o-mini"
    LLM_TIMEOUT_SECONDS: float = 15.0
    ACTION_PROPOSAL_TTL_MINUTES: int = 15
    AI_RATE_LIMIT_REQUESTS: int = 30
    AI_RATE_LIMIT_WINDOW_SECONDS: int = 60
    AGENT_MAX_STEPS: int = 6
    AGENT_TIMEZONE: str = "Asia/Kolkata"
    DEMO_PATIENT_EMAIL: str = ""

    # Voice Processing Abstraction (STT / TTS independent of chat deployment)
    VOICE_PROVIDER: Literal["mock", "azure_openai", "openai", "azure_realtime"] = "mock"
    VOICE_CONSENT_REVISION: str = "1"
    AZURE_OPENAI_REALTIME_DEPLOYMENT: str = "gpt-realtime"
    AZURE_OPENAI_STT_DEPLOYMENT: str = ""
    AZURE_OPENAI_TTS_DEPLOYMENT: str = ""
    OPENAI_STT_MODEL: str = "whisper-1"
    OPENAI_TTS_MODEL: str = "gpt-4o-mini-tts"

    # RAG & Vector Embeddings (PostgreSQL + pgvector)
    EMBEDDING_PROVIDER: Literal["deterministic", "gemini"] = "deterministic"
    GEMINI_EMBEDDING_MODEL: str = "gemini-embedding-001"
    EMBEDDING_DIMENSION: int = 768
    RAG_TOP_K: int = 4
    RAG_MIN_SIMILARITY_SCORE: float = 0.25
    KNOWLEDGE_BASE_DIR: str = "data/knowledge_base"

    # Multilingual & Translation Provider Abstraction (English, Hindi, Kannada, Bengali)
    TRANSLATION_PROVIDER: Literal[
        "mock", "indictrans2_http", "indictrans2_local", "gemini", "azure_openai"
    ] = "mock"
    # Video consults: rooms are generated per consult; point at a self-hosted Jitsi or JaaS.
    VIDEO_MEETING_BASE_URL: str = "https://meet.jit.si"
    INDICTRANS2_ENDPOINT_URL: str = ""
    INDICTRANS2_MODEL_NAME: str = "ai4bharat/indictrans2-en-indic-dist-200M"
    TRANSLATION_TIMEOUT_SECONDS: float = 15.0

    # Database configuration (credentials must come from environment / .env)
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_DB: str = "patient_journey"
    POSTGRES_USER: str = "app_user"
    POSTGRES_PASSWORD: str = ""
    DATABASE_URL: str | None = None

    @field_validator("JWT_SECRET_KEY")
    @classmethod
    def validate_jwt_secret_length(cls, value: str) -> str:
        if len(value) < 32:
            raise ValueError("JWT_SECRET_KEY must be at least 32 characters long.")
        return value

    @model_validator(mode="after")
    def validate_environment_guards(self) -> "Settings":
        if self.ENVIRONMENT == "production" and (
            "dev-only" in self.JWT_SECRET_KEY or "replace" in self.JWT_SECRET_KEY
        ):
            raise ValueError("Production requires a strong, non-default JWT_SECRET_KEY.")
        if self.LLM_PROVIDER == "gemini" and not self.GEMINI_API_KEY.strip():
            raise ValueError("GEMINI_API_KEY must be set when LLM_PROVIDER=gemini.")
        if self.LLM_PROVIDER == "azure_openai":
            if (
                not self.AZURE_OPENAI_ENDPOINT.strip()
                or not self.AZURE_OPENAI_API_KEY.strip()
                or not self.AZURE_OPENAI_DEPLOYMENT.strip()
            ):
                raise ValueError(
                    "AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_API_KEY, and AZURE_OPENAI_DEPLOYMENT "
                    "must be set when LLM_PROVIDER=azure_openai."
                )
        if self.VOICE_PROVIDER == "azure_realtime" and (
            not self.AZURE_OPENAI_ENDPOINT.strip()
            or not self.AZURE_OPENAI_API_KEY.strip()
            or not self.AZURE_OPENAI_REALTIME_DEPLOYMENT.strip()
        ):
            raise ValueError(
                "AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_API_KEY, and "
                "AZURE_OPENAI_REALTIME_DEPLOYMENT must be set when VOICE_PROVIDER=azure_realtime."
            )
        if self.LLM_PROVIDER == "openai" and not self.OPENAI_API_KEY.strip():
            raise ValueError("OPENAI_API_KEY must be set when LLM_PROVIDER=openai.")
        if self.EMBEDDING_PROVIDER == "gemini" and not self.GEMINI_API_KEY.strip():
            raise ValueError("GEMINI_API_KEY must be set when EMBEDDING_PROVIDER=gemini.")
        if self.TRANSLATION_PROVIDER == "gemini" and not self.GEMINI_API_KEY.strip():
            raise ValueError("GEMINI_API_KEY must be set when TRANSLATION_PROVIDER=gemini.")
        if (
            self.TRANSLATION_PROVIDER == "indictrans2_http"
            and not self.INDICTRANS2_ENDPOINT_URL.strip()
        ):
            raise ValueError(
                "INDICTRANS2_ENDPOINT_URL must be set when TRANSLATION_PROVIDER=indictrans2_http."
            )
        return self

    @property
    def resolved_database_url(self) -> str:
        """Build database connection string without embedding credentials in code."""
        if self.DATABASE_URL:
            # Managed Postgres providers supply driverless URL schemes.
            for scheme in ("postgresql://", "postgres://"):
                if self.DATABASE_URL.startswith(scheme):
                    return "postgresql+psycopg://" + self.DATABASE_URL.removeprefix(scheme)
            return self.DATABASE_URL
        if self.POSTGRES_PASSWORD:
            encoded_password = quote_plus(self.POSTGRES_PASSWORD)
            return (
                f"postgresql+psycopg://{self.POSTGRES_USER}:{encoded_password}"
                f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
            )
        return "sqlite+pysqlite:///./patient_journey_dev.db"

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
