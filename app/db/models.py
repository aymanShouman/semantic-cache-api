"""ORM models for persistent semantic cache, API keys, and request metrics."""

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    Text,
    TypeDecorator,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class EmbeddingVector(TypeDecorator):
    """Uses native pgvector Vector(dim) on PostgreSQL, JSON text on SQLite for unit tests."""

    impl = Text
    cache_ok = True

    def __init__(self, dim: int = 384, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.dim = dim

    def load_dialect_impl(self, dialect: Any) -> Any:
        if dialect.name == "postgresql":
            return dialect.type_descriptor(Vector(self.dim))
        return dialect.type_descriptor(Text())

    def process_bind_param(self, value: Any, dialect: Any) -> Any:
        if value is None:
            return None
        if dialect.name == "postgresql":
            return list(value)
        return json.dumps(list(value))

    def process_result_value(self, value: Any, dialect: Any) -> Any:
        if value is None:
            return None
        if dialect.name == "postgresql":
            return list(value)
        if isinstance(value, str):
            return json.loads(value)
        return list(value)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class CacheEntry(Base):
    """Persistent semantic cache entry backed by PostgreSQL + pgvector."""

    __tablename__ = "cache_entries"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    query_text: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_query: Mapped[str] = mapped_column(Text, nullable=False)
    query_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    response_text: Mapped[str] = mapped_column(Text, nullable=False)

    embedding: Mapped[list[float]] = mapped_column(EmbeddingVector(384), nullable=False)

    # Versioning to prevent cross-model stale cache reuse
    llm_model: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    embedding_model_version: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    namespace: Mapped[str] = mapped_column(String(64), nullable=False, default="default", index=True)

    # Safety & validity metadata
    prompt_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_valid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)

    # Usage & eviction metadata
    hit_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    last_accessed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, index=True
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)

    __table_args__ = (
        UniqueConstraint(
            "query_hash",
            "llm_model",
            "embedding_model_version",
            "namespace",
            name="uq_cache_exact_key",
        ),
        Index("ix_cache_lookup", "namespace", "llm_model", "embedding_model_version", "is_valid"),
    )


class ApiKey(Base):
    """Hashed API keys for authenticated public access."""

    __tablename__ = "api_keys"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    key_prefix: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)

    rpm_limit: Mapped[int | None] = mapped_column(Integer, nullable=True)
    daily_request_quota: Mapped[int | None] = mapped_column(Integer, nullable=True)
    daily_llm_quota: Mapped[int | None] = mapped_column(Integer, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class RequestMetric(Base):
    """Persistent request-level metrics for analytics and hit-rate reporting."""

    __tablename__ = "request_metrics"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    api_key_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    source: Mapped[str] = mapped_column(String(32), nullable=False, index=True)  # exact_cache | semantic_cache | llm | error
    similarity_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    latency_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    tokens_saved: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    llm_model: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    safety_bypassed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow, index=True)


class UsageBucket(Base):
    """Persistent atomic rate-limit & quota counters (survive restarts & spin-downs)."""

    __tablename__ = "usage_buckets"

    api_key_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    window_type: Mapped[str] = mapped_column(String(24), primary_key=True)  # rpm | daily_req | daily_llm
    window_key: Mapped[str] = mapped_column(String(32), primary_key=True)  # e.g. 2026-12-12T15:30 or 2026-12-12
    count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

