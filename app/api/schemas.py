"""Pydantic request/response schemas with strict validation."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class QueryRequest(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=4000, description="User query text")
    namespace: str = Field(
        default="default",
        min_length=1,
        max_length=64,
        pattern=r"^[a-zA-Z0-9_\-]+$",
        description="Logical cache namespace",
    )
    bypass_cache: bool = Field(default=False, description="Force fresh LLM call if true")


class QueryResponse(BaseModel):
    source: Literal["exact_cache", "semantic_cache", "cloud_llm"]
    answer: str
    similarity_score: float = Field(..., ge=0.0, le=1.0)
    response_time_ms: float = Field(..., ge=0.0)
    llm_model: str
    embedding_model_version: str
    tokens_saved: int = Field(default=0, ge=0)
    safety_bypassed: bool = False
    bypass_reason: str | None = None


class HealthResponse(BaseModel):
    """Pure liveness response — does NOT depend on database or ML model state."""

    status: Literal["ok"]
    version: str


class ReadinessResponse(BaseModel):
    status: Literal["ready"]
    database: str
    embedding_loaded: bool
    llm_provider: str
    llm_model: str


class StatsResponse(BaseModel):
    total_requests: int
    exact_cache_hits: int
    semantic_cache_hits: int
    llm_calls: int
    errors: int
    cache_hit_rate_percent: float
    llm_call_reduction_percent: float
    avg_cache_latency_ms: float
    avg_llm_latency_ms: float
    total_tokens_saved: int
    safety_bypasses: int
    active_cache_entries: int


class CacheEntrySummary(BaseModel):
    id: str
    query_text: str
    llm_model: str
    embedding_model_version: str
    namespace: str
    hit_count: int
    is_valid: bool
    created_at: datetime
    last_accessed_at: datetime
    expires_at: datetime | None


class CreateApiKeyRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=128)
    rpm_limit: int | None = Field(default=None, ge=1, le=300)
    daily_request_quota: int | None = Field(default=None, ge=1, le=10000)
    daily_llm_quota: int | None = Field(default=None, ge=1, le=5000)


class CreateApiKeyResponse(BaseModel):
    id: str
    name: str
    key_prefix: str
    api_key: str = Field(..., description="Shown ONCE. Store securely.")
    created_at: datetime


class ApiKeySummary(BaseModel):
    id: str
    name: str
    key_prefix: str
    is_active: bool
    rpm_limit: int | None
    daily_request_quota: int | None
    daily_llm_quota: int | None
    created_at: datetime
    last_used_at: datetime | None
