"""Application configuration, loaded from environment variables (and an optional .env file)."""
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",  # unknown env vars are ignored, not errors
        case_sensitive=False,
        # A validation error would otherwise echo the rejected value, e.g. a DATABASE_URL
        # containing the password, into startup logs.
        hide_input_in_errors=True,
    )

    app_name: str = "AI Shopping Assistant"
    app_env: Literal["development", "testing", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    log_format: Literal["json", "console"] = "json"

    # --- Database (PostgreSQL via asyncpg). No default: credentials never live in code. ---
    database_url: SecretStr | None = None  # SecretStr keeps the password out of logs/reprs
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=10, ge=0, le=100)
    db_pool_timeout: float = Field(default=30.0, gt=0)  # seconds to wait for a free connection
    db_connect_timeout: float = Field(default=5.0, gt=0)  # seconds to open a new connection
    db_echo: bool = False  # True logs every SQL statement (incl. parameters): dev only

    # --- Module 4: embeddings + ChromaDB retrieval ---
    embedding_model: str = Field(default="sentence-transformers/all-MiniLM-L6-v2", min_length=1)
    embedding_batch_size: int = Field(default=32, ge=1, le=512)
    chroma_persist_directory: str = Field(default="./data/chroma", min_length=1)  # relative to the CWD
    chroma_collection_name: str = Field(
        default="products", pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._-]{1,510}[a-zA-Z0-9]$"
    )
    retrieval_top_k: int = Field(default=10, ge=1, le=100)  # default number of search results
    retrieval_candidate_pool: int = Field(default=100, ge=1, le=1000)  # semantic candidates before filtering

    # --- Module 5: Claude (Anthropic) integration ---
    # No default for the key or the model: credentials never live in code and the model is never
    # chosen silently. A missing value makes the assistant endpoint answer 503, nothing else.
    anthropic_api_key: SecretStr | None = None
    anthropic_model: str | None = None
    anthropic_max_tokens: int = Field(default=1024, ge=64, le=8192)
    anthropic_timeout_seconds: float = Field(default=30.0, gt=0, le=300)
    anthropic_max_retries: int = Field(default=2, ge=0, le=5)  # retries of transient failures only
    anthropic_retry_base_delay_seconds: float = Field(default=0.5, ge=0, le=30)
    assistant_default_top_k: int = Field(default=5, ge=1, le=20)
    assistant_context_max_chars: int = Field(default=12000, ge=1000, le=100000)

    @field_validator("anthropic_api_key", "anthropic_model", mode="before")
    @classmethod
    def _blank_is_unset(cls, value: object) -> object:
        # `ANTHROPIC_API_KEY=` in a .env file is an empty string: treat it as "not configured".
        if isinstance(value, str) and not value.strip():
            return None
        return value.strip() if isinstance(value, str) else value

    @field_validator("log_level", mode="before")
    @classmethod
    def _normalize_log_level(cls, value: object) -> object:
        return value.upper() if isinstance(value, str) else value

    @field_validator("database_url")
    @classmethod
    def _require_asyncpg_driver(cls, value: SecretStr | None) -> SecretStr | None:
        # Message must not echo the URL: it contains the password.
        if value is not None and not value.get_secret_value().startswith("postgresql+asyncpg://"):
            raise ValueError("DATABASE_URL must start with 'postgresql+asyncpg://'")
        return value

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"


@lru_cache
def get_settings() -> Settings:
    """Load settings once per process. Tests build Settings directly instead."""
    return Settings()
