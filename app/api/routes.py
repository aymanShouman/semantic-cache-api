"""FastAPI routers separating public health, authenticated queries, and admin ops."""

import logging
import time

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import HTMLResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import __version__
from app.api.ui import UI_HTML
from app.api.schemas import (
    ApiKeySummary,
    CacheEntrySummary,
    CreateApiKeyRequest,
    CreateApiKeyResponse,
    HealthResponse,
    QueryRequest,
    QueryResponse,
    ReadinessResponse,
    StatsResponse,
)
from app.cache.engine import SemanticCacheEngine
from app.config import Settings, get_settings
from app.db.models import ApiKey, CacheEntry, RequestMetric
from app.db.session import check_db_health, get_db
from app.embeddings import factory as embedding_factory
from app.llm import factory as llm_factory
from app.llm.base import LLMProviderError
from app.security.auth import (
    authenticate_admin,
    authenticate_api_key,
    generate_api_key,
    hash_api_key,
)
from app.security.rate_limit import RateLimiter

logger = logging.getLogger(__name__)

public_router = APIRouter(tags=["Public"])
query_router = APIRouter(tags=["Semantic Cache API"])
admin_router = APIRouter(prefix="/admin", tags=["Admin"], dependencies=[Depends(authenticate_admin)])

# Shared process-local singletons (configured at startup in main.py)
rate_limiter = RateLimiter()
cache_engine = SemanticCacheEngine()


def configure_runtime(settings: Settings) -> None:
    global rate_limiter, cache_engine
    rate_limiter = RateLimiter(
        requests_per_minute=settings.rate_limit_per_minute,
        daily_request_quota=settings.daily_request_quota,
        daily_llm_quota=settings.daily_llm_call_quota,
    )
    cache_engine = SemanticCacheEngine(
        similarity_threshold=settings.cache_similarity_threshold,
        ttl_seconds=settings.cache_ttl_seconds,
        max_entries=settings.cache_max_entries,
        enable_exact_match=settings.cache_enable_exact_match,
        enable_safety_guards=settings.cache_enable_safety_guards,
        top_k=settings.cache_top_k,
    )


def _record_metric(
    db: Session,
    api_key_id: str | None,
    source: str,
    similarity_score: float,
    latency_ms: float,
    tokens_saved: int,
    llm_model: str,
    safety_bypassed: bool = False,
) -> None:
    try:
        db.add(
            RequestMetric(
                api_key_id=api_key_id,
                source=source,
                similarity_score=similarity_score,
                latency_ms=latency_ms,
                tokens_saved=tokens_saved,
                llm_model=llm_model,
                safety_bypassed=safety_bypassed,
            )
        )
        db.commit()
    except Exception as exc:
        db.rollback()
        logger.error(
            "Failed to record request metric (source=%s, error=%s)",
            source,
            type(exc).__name__,
        )


# ---------------------------------------------------------------------------
# Public Endpoints (no auth required)
# ---------------------------------------------------------------------------
@public_router.get("/")
def root() -> dict[str, str]:
    return {
        "service": "Semantic Caching LLM API",
        "version": __version__,
        "ui": "/ui",
        "docs": "/docs",
        "health": "/health",
        "ready": "/ready",
        "note": "POST /query requires an X-API-Key header.",
    }


@public_router.get("/ui", response_class=HTMLResponse)
def ui() -> HTMLResponse:
    """Self-contained zero-CDN interactive web console."""
    return HTMLResponse(content=UI_HTML)


@public_router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Pure liveness probe: confirms the HTTP process is alive.

    Intentionally does NOT query PostgreSQL or inspect embedding model state.
    Use GET /ready for dependency readiness checks.
    """
    return HealthResponse(status="ok", version=__version__)


@public_router.get("/ready", response_model=ReadinessResponse)
def ready(settings: Settings = Depends(get_settings)) -> ReadinessResponse:
    """Readiness probe: verifies database (+pgvector) AND loaded embedding provider."""
    db_ok, db_msg = check_db_health()
    if not db_ok:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Service not ready: {db_msg}",
        )
    if embedding_factory._provider is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service not ready: embedding model is not loaded",
        )
    return ReadinessResponse(
        status="ready",
        database="ok",
        embedding_loaded=True,
        llm_provider=settings.llm_provider,
        llm_model=settings.groq_model,
    )


# ---------------------------------------------------------------------------
# Authenticated Query Endpoint
# ---------------------------------------------------------------------------
@query_router.post("/query", response_model=QueryResponse)
def query(
    request: QueryRequest,
    api_key: ApiKey = Depends(authenticate_api_key),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> QueryResponse:
    prompt = request.prompt.strip()
    if not prompt:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Prompt cannot be empty.")
    if len(prompt) > settings.max_prompt_chars:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Prompt exceeds maximum length of {settings.max_prompt_chars} characters.",
        )

    # Enforce persistent, concurrency-safe per-user RPM and daily request quota
    rate_limiter.check_request(
        db=db,
        key_id=api_key.id,
        rpm_override=api_key.rpm_limit,
        daily_quota_override=api_key.daily_request_quota,
    )

    start = time.perf_counter()

    try:
        emb_provider = embedding_factory.get_embedding_provider()
        query_vec = emb_provider.embed(prompt)
    except Exception as exc:
        logger.exception("Embedding generation failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Embedding service unavailable.",
        ) from exc

    llm_model = settings.groq_model

    # Cache lookup (unless caller explicitly requested bypass)
    similarity_score = 0.0
    safety_bypassed = False
    bypass_reason: str | None = None

    if not request.bypass_cache:
        lookup = cache_engine.lookup(
            db=db,
            query_text=prompt,
            query_embedding=query_vec,
            llm_model=llm_model,
            embedding_model_version=emb_provider.model_version,
            namespace=request.namespace,
        )
        similarity_score = lookup.similarity_score
        safety_bypassed = lookup.safety_bypassed
        bypass_reason = lookup.bypass_reason

        if lookup.hit and lookup.entry is not None:
            latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
            tokens_saved = lookup.entry.prompt_tokens + lookup.entry.completion_tokens
            _record_metric(
                db=db,
                api_key_id=api_key.id,
                source=lookup.source,
                similarity_score=round(similarity_score, 4),
                latency_ms=latency_ms,
                tokens_saved=tokens_saved,
                llm_model=llm_model,
            )
            return QueryResponse(
                source="exact_cache" if lookup.source == "exact_cache" else "semantic_cache",
                answer=lookup.entry.response_text,
                similarity_score=round(similarity_score, 4),
                response_time_ms=latency_ms,
                llm_model=llm_model,
                embedding_model_version=emb_provider.model_version,
                tokens_saved=tokens_saved,
                safety_bypassed=False,
                bypass_reason=None,
            )

    # Cache miss -> enforce persistent LLM-specific daily quota before calling Groq
    rate_limiter.check_and_consume_llm_quota(
        db=db,
        key_id=api_key.id,
        daily_llm_override=api_key.daily_llm_quota,
    )

    try:
        llm_provider = llm_factory.get_llm_provider()
        llm_resp = llm_provider.generate(prompt)
    except LLMProviderError as exc:
        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
        _record_metric(
            db=db,
            api_key_id=api_key.id,
            source="error",
            similarity_score=round(similarity_score, 4),
            latency_ms=latency_ms,
            tokens_saved=0,
            llm_model=llm_model,
            safety_bypassed=safety_bypassed,
        )
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("LLM provider initialization/call failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="LLM provider is not available.",
        ) from exc

    # Persist in PostgreSQL + pgvector
    cache_engine.store(
        db=db,
        query_text=prompt,
        response_text=llm_resp.text,
        query_embedding=query_vec,
        llm_model=llm_model,
        embedding_model_version=emb_provider.model_version,
        namespace=request.namespace,
        prompt_tokens=llm_resp.prompt_tokens,
        completion_tokens=llm_resp.completion_tokens,
    )

    latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
    _record_metric(
        db=db,
        api_key_id=api_key.id,
        source="llm",
        similarity_score=round(similarity_score, 4),
        latency_ms=latency_ms,
        tokens_saved=0,
        llm_model=llm_model,
        safety_bypassed=safety_bypassed,
    )

    return QueryResponse(
        source="cloud_llm",
        answer=llm_resp.text,
        similarity_score=round(similarity_score, 4),
        response_time_ms=latency_ms,
        llm_model=llm_model,
        embedding_model_version=emb_provider.model_version,
        tokens_saved=0,
        safety_bypassed=safety_bypassed,
        bypass_reason=bypass_reason,
    )


# ---------------------------------------------------------------------------
# Administrative Endpoints (X-Admin-Key required)
# ---------------------------------------------------------------------------
@admin_router.get("/stats", response_model=StatsResponse)
def get_stats(db: Session = Depends(get_db)) -> StatsResponse:
    total = db.execute(select(func.count(RequestMetric.id))).scalar_one()
    exact_hits = db.execute(
        select(func.count(RequestMetric.id)).where(RequestMetric.source == "exact_cache")
    ).scalar_one()
    semantic_hits = db.execute(
        select(func.count(RequestMetric.id)).where(RequestMetric.source == "semantic_cache")
    ).scalar_one()
    llm_calls = db.execute(
        select(func.count(RequestMetric.id)).where(RequestMetric.source == "llm")
    ).scalar_one()
    errors = db.execute(
        select(func.count(RequestMetric.id)).where(RequestMetric.source == "error")
    ).scalar_one()
    safety_bypasses = db.execute(
        select(func.count(RequestMetric.id)).where(RequestMetric.safety_bypassed.is_(True))
    ).scalar_one()
    tokens_saved = db.execute(select(func.coalesce(func.sum(RequestMetric.tokens_saved), 0))).scalar_one()

    avg_cache_ms = db.execute(
        select(func.coalesce(func.avg(RequestMetric.latency_ms), 0.0)).where(
            RequestMetric.source.in_(["exact_cache", "semantic_cache"])
        )
    ).scalar_one()
    avg_llm_ms = db.execute(
        select(func.coalesce(func.avg(RequestMetric.latency_ms), 0.0)).where(RequestMetric.source == "llm")
    ).scalar_one()

    active_entries = db.execute(
        select(func.count(CacheEntry.id)).where(CacheEntry.is_valid.is_(True))
    ).scalar_one()

    total_hits = exact_hits + semantic_hits
    denom = max(1, total - errors)
    hit_rate = round((total_hits / denom) * 100.0, 2) if (total - errors) > 0 else 0.0

    return StatsResponse(
        total_requests=total,
        exact_cache_hits=exact_hits,
        semantic_cache_hits=semantic_hits,
        llm_calls=llm_calls,
        errors=errors,
        cache_hit_rate_percent=hit_rate,
        llm_call_reduction_percent=hit_rate,
        avg_cache_latency_ms=round(float(avg_cache_ms), 2),
        avg_llm_latency_ms=round(float(avg_llm_ms), 2),
        total_tokens_saved=int(tokens_saved),
        safety_bypasses=safety_bypasses,
        active_cache_entries=active_entries,
    )


@admin_router.get("/cache", response_model=list[CacheEntrySummary])
def list_cache_entries(
    limit: int = Query(default=50, ge=1, le=200),
    namespace: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[CacheEntrySummary]:
    stmt = select(CacheEntry).order_by(CacheEntry.last_accessed_at.desc()).limit(limit)
    if namespace:
        stmt = stmt.where(CacheEntry.namespace == namespace)
    rows = db.execute(stmt).scalars().all()
    return [
        CacheEntrySummary(
            id=r.id,
            query_text=r.query_text,
            llm_model=r.llm_model,
            embedding_model_version=r.embedding_model_version,
            namespace=r.namespace,
            hit_count=r.hit_count,
            is_valid=r.is_valid,
            created_at=r.created_at,
            last_accessed_at=r.last_accessed_at,
            expires_at=r.expires_at,
        )
        for r in rows
    ]


@admin_router.delete("/cache/{entry_id}")
def invalidate_cache_entry(entry_id: str, db: Session = Depends(get_db)) -> dict[str, str]:
    ok = cache_engine.invalidate_entry(db, entry_id)
    if not ok:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cache entry not found.")
    return {"status": "invalidated", "id": entry_id}


@admin_router.delete("/cache")
def clear_cache(namespace: str | None = Query(default=None), db: Session = Depends(get_db)) -> dict[str, int]:
    deleted = cache_engine.clear(db, namespace=namespace)
    return {"deleted": deleted}


@admin_router.post("/cache/purge")
def purge_expired_entries(db: Session = Depends(get_db)) -> dict[str, int]:
    deleted = cache_engine.purge_expired(db)
    return {"purged": deleted}


@admin_router.post("/keys", response_model=CreateApiKeyResponse, status_code=status.HTTP_201_CREATED)
def create_api_key(
    request: CreateApiKeyRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> CreateApiKeyResponse:
    raw_key = generate_api_key()
    key_hash = hash_api_key(raw_key, settings.api_key_pepper)
    record = ApiKey(
        name=request.name.strip(),
        key_prefix=raw_key[:10],
        key_hash=key_hash,
        is_active=True,
        rpm_limit=request.rpm_limit,
        daily_request_quota=request.daily_request_quota,
        daily_llm_quota=request.daily_llm_quota,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return CreateApiKeyResponse(
        id=record.id,
        name=record.name,
        key_prefix=record.key_prefix,
        api_key=raw_key,
        created_at=record.created_at,
    )


@admin_router.get("/keys", response_model=list[ApiKeySummary])
def list_api_keys(db: Session = Depends(get_db)) -> list[ApiKeySummary]:
    rows = db.execute(select(ApiKey).order_by(ApiKey.created_at.desc())).scalars().all()
    return [
        ApiKeySummary(
            id=r.id,
            name=r.name,
            key_prefix=r.key_prefix,
            is_active=r.is_active,
            rpm_limit=r.rpm_limit,
            daily_request_quota=r.daily_request_quota,
            daily_llm_quota=r.daily_llm_quota,
            created_at=r.created_at,
            last_used_at=r.last_used_at,
        )
        for r in rows
    ]


@admin_router.delete("/keys/{key_id}")
def revoke_api_key(key_id: str, db: Session = Depends(get_db)) -> dict[str, str]:
    record = db.execute(select(ApiKey).where(ApiKey.id == key_id)).scalar_one_or_none()
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API key not found.")
    record.is_active = False
    db.commit()
    return {"status": "revoked", "id": key_id}
