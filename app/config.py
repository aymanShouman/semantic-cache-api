from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration loaded strictly from environment variables.

    Zero secrets are hardcoded in source code.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_env: Literal["development", "staging", "production", "test"] = "development"
    app_name: str = "Semantic Caching LLM API"
    log_level: str = "INFO"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000", "http://localhost:8000"])

    # Database (PostgreSQL + pgvector)
    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/semantic_cache"
    db_pool_size: int = 3
    db_max_overflow: int = 2
    db_pool_timeout: int = 15
    db_pool_recycle: int = 300

    # LLM Provider
    llm_provider: Literal["groq", "mock"] = "groq"
    groq_api_key: str = ""
    groq_model: str = "qwen/qwen3.8-27b"
    llm_timeout_seconds: float = 30.0
    llm_max_tokens: int = 1024
    llm_temperature: float = 0.2

    # Embedding Provider
    embedding_provider: Literal["onnx", "sentence_transformers", "mock"] = "onnx"
    embedding_model_name: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_model_version: str = "all-MiniLM-L6-v2-onnx-v1"
    embedding_dim: int = 384
    embedding_onnx_file: str = "onnx/model_quint8_avx2.onnx"
    embedding_cache_dir: str = "/tmp/hf_cache"
    embedding_load_on_startup: bool = True

    # Semantic Cache
    cache_similarity_threshold: float = Field(default=0.86, ge=0.0, le=1.0)
    cache_ttl_seconds: int = Field(default=86400, ge=0)
    cache_max_entries: int = Field(default=5000, ge=1)
    cache_enable_exact_match: bool = True
    cache_enable_safety_guards: bool = True
    cache_top_k: int = Field(default=5, ge=1, le=20)

    # Security
    admin_api_key: str = ""
    api_key_pepper: str = ""
    max_prompt_chars: int = Field(default=4000, ge=10, le=32000)
    max_request_body_bytes: int = Field(default=16384, ge=256, le=1048576)

    # Rate Limiting & Quotas (per API key)
    rate_limit_per_minute: int = Field(default=15, ge=1)
    daily_request_quota: int = Field(default=200, ge=1)
    daily_llm_call_quota: int = Field(default=50, ge=1)

    @property
    def effective_database_url(self) -> str:
        """Normalize postgres:// or postgresql:// URLs to use psycopg v3 driver."""
        url = self.database_url.strip()
        if url.startswith("postgres://"):
            url = "postgresql+psycopg://" + url[len("postgres://") :]
        elif url.startswith("postgresql://") and "+psycopg" not in url:
            url = "postgresql+psycopg://" + url[len("postgresql://") :]
        return url


@lru_cache
def get_settings() -> Settings:
    return Settings()
