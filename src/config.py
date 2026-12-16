"""Application configuration via Pydantic Settings."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_JWT_SECRET = "dev-only-change-me-please-32-bytes!"


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables and optional `.env`."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ---- App ----
    APP_NAME: str = "SotaMed Portal"
    APP_ENV: Literal["development", "production", "test"] = "development"
    APP_HOST: str = "0.0.0.0"
    APP_PORT: int = 8000
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    CORS_ORIGINS: str = "http://localhost:3000"

    # ---- Security ----
    JWT_SECRET: str = DEFAULT_JWT_SECRET
    JWT_EXPIRE_MINUTES: int = 60
    SEED_PASSWORD: str = "Demo@123"

    # ---- Database ----
    DATABASE_URL: str = "sqlite:///./data/app.db"

    # ---- LLM Cascade Router ----
    LLM_PROVIDER: Literal["openai", "google"] = "openai"
    OPENAI_API_KEY: str = ""
    OPENAI_BASE_URL: str = ""
    GOOGLE_API_KEY: str = ""
    MODEL_CLASSIFY: str = "gpt-4o-mini"
    MODEL_GENERATE: str = "gpt-4o"
    MODEL_JUDGE: str = "gpt-4o-mini"
    LLM_TEMPERATURE: float = 0.7
    LLM_REASONING_EFFORT: Literal["none", "minimal", "low", "medium", "high"] = "none"

    # ---- Summary Pipeline ----
    SUMMARY_LLM_MODE: Literal["cache_only", "off", "live"] = "cache_only"
    SUMMARY_WAIT_SECONDS: int = 20
    SUMMARY_REASONING_EFFORT: Literal["none", "minimal", "low", "medium", "high"] = "none"
    SUMMARY_LLM_CACHE: bool = True
    SUMMARY_PROMPT_CACHE: Literal["default", "off", "prefix"] = "default"
    SUMMARY_SERVICE_TIER: Literal["default", "flex"] = "default"
    AGENT_V2_DEID: bool = True

    # ---- Assistant ----
    ASSISTANT_MODEL: str = ""
    ASSISTANT_MAX_STEPS: int = 6
    ASSISTANT_REASONING_EFFORT: Literal["none", "minimal", "low", "medium", "high"] = "low"
    ASSISTANT_HISTORY_TTL_HOURS: int = 24
    ASSISTANT_POLISH: bool = True

    # ---- External Prescription OCR ----
    OCR_RX_ENABLED: bool = False
    OCR_RX_MODEL: str = "gpt-4o-mini"
    OCR_RX_REASONING_EFFORT: Literal["none", "minimal", "low", "medium", "high"] = "low"
    OCR_RX_DAILY_LIMIT: int = 200

    # ---- Object Storage (PDF Forms) ----
    S3_ENDPOINT_URL: str = "http://localhost:9000"
    S3_PUBLIC_URL: str = ""
    S3_ACCESS_KEY: str = "s3dev"
    S3_SECRET_KEY: str = "s3dev-secret"
    S3_BUCKET: str = "ehr-documents"
    S3_REGION: str = "us-east-1"
    S3_URL_TTL_SECONDS: int = 300
    PDF_DELIVERY: Literal["presigned", "proxy"] = "presigned"

    # ---- Demo (Ignored when APP_ENV=production) ----
    DEMO_MODE: bool = False
    SUMMARY_FAULT: str = ""

    @model_validator(mode="after")
    def validate_production_security(self) -> Settings:
        """Enforce strong, non-default JWT_SECRET in production."""
        if self.APP_ENV == "production":
            if self.JWT_SECRET == DEFAULT_JWT_SECRET or len(self.JWT_SECRET) < 32:
                raise ValueError(
                    "JWT_SECRET must be >= 32 characters and not the default dev secret "
                    "when APP_ENV=production."
                )
            if self.DEMO_MODE:
                self.DEMO_MODE = False
        return self

    @property
    def cors_origins_list(self) -> list[str]:
        """Return parsed list of allowed CORS origins."""
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()


def reset_settings_cache() -> None:
    """Clear cached Settings (useful in tests when env vars change)."""
    get_settings.cache_clear()
