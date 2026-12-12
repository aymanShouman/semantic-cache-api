"""Persistent Semantic Cache Engine backed by PostgreSQL + pgvector."""

import hashlib
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import numpy as np
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.cache.safety import check_semantic_match_safety
from app.db.models import CacheEntry

logger = logging.getLogger(__name__)

_WHITESPACE_RE = re.compile(r"\s+")


def normalize_query(text: str) -> str:
    return _WHITESPACE_RE.sub(" ", text.strip().lower())


def compute_query_hash(normalized_query: str) -> str:
    return hashlib.sha256(normalized_query.encode("utf-8")).hexdigest()


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


@dataclass(frozen=True)
class CacheLookupResult:
    hit: bool
    source: str  # "exact_cache" | "semantic_cache" | "miss"
    entry: CacheEntry | None = None
    similarity_score: float = 0.0
    safety_bypassed: bool = False
    bypass_reason: str | None = None


class SemanticCacheEngine:
    def __init__(
        self,
        similarity_threshold: float = 0.86,
        ttl_seconds: int = 86400,
        max_entries: int = 5000,
        enable_exact_match: bool = True,
        enable_safety_guards: bool = True,
        top_k: int = 5,
    ) -> None:
        self.similarity_threshold = similarity_threshold
        self.ttl_seconds = ttl_seconds
        self.max_entries = max_entries
        self.enable_exact_match = enable_exact_match
        self.enable_safety_guards = enable_safety_guards
        self.top_k = top_k

    def _is_expired(self, entry: CacheEntry, now: datetime) -> bool:
        expires_at = _as_utc(entry.expires_at)
        return expires_at is not None and expires_at <= now

    def lookup(
        self,
        db: Session,
        query_text: str,
        query_embedding: list[float],
        llm_model: str,
        embedding_model_version: str,
        namespace: str = "default",
        threshold_override: float | None = None,
    ) -> CacheLookupResult:
        """Lookup an exact or semantically similar valid cache entry."""
        threshold = self.similarity_threshold if threshold_override is None else threshold_override
        norm_query = normalize_query(query_text)
        q_hash = compute_query_hash(norm_query)
        now = _utcnow()

        try:
            # 1. Fast Exact Match lookup
            if self.enable_exact_match:
                exact_stmt = (
                    select(CacheEntry)
                    .where(
                        CacheEntry.query_hash == q_hash,
                        CacheEntry.llm_model == llm_model,
                        CacheEntry.embedding_model_version == embedding_model_version,
                        CacheEntry.namespace == namespace,
                        CacheEntry.is_valid.is_(True),
                    )
                    .limit(1)
                )
                exact_entry = db.execute(exact_stmt).scalar_one_or_none()
                if exact_entry is not None and not self._is_expired(exact_entry, now):
                    self._record_hit(db, exact_entry.id, now)
                    return CacheLookupResult(
                        hit=True,
                        source="exact_cache",
                        entry=exact_entry,
                        similarity_score=1.0,
                    )

            # 2. Vector similarity search
            candidates = self._search_candidates(
                db=db,
                query_embedding=query_embedding,
                llm_model=llm_model,
                embedding_model_version=embedding_model_version,
                namespace=namespace,
                now=now,
            )

            best_score = 0.0
            safety_bypassed = False
            bypass_reason: str | None = None

            for entry, score in candidates:
                if score > best_score:
                    best_score = score
                if score < threshold:
                    continue

                if self.enable_safety_guards:
                    check = check_semantic_match_safety(
                        incoming_query=query_text,
                        cached_query=entry.query_text,
                        similarity_score=score,
                    )
                    if not check.safe:
                        safety_bypassed = True
                        bypass_reason = check.reason
                        logger.info(
                            "Cache safety guard bypassed match (score=%.4f, reason=%s)",
                            score,
                            check.reason,
                        )
                        continue

                self._record_hit(db, entry.id, now)
                return CacheLookupResult(
                    hit=True,
                    source="semantic_cache",
                    entry=entry,
                    similarity_score=score,
                )

            return CacheLookupResult(
                hit=False,
                source="miss",
                similarity_score=best_score,
                safety_bypassed=safety_bypassed,
                bypass_reason=bypass_reason,
            )

        except SQLAlchemyError as exc:
            logger.warning("Database error during cache lookup (falling back to LLM): %s", type(exc).__name__)
            db.rollback()
            return CacheLookupResult(hit=False, source="miss", similarity_score=0.0)

    def _search_candidates(
        self,
        db: Session,
        query_embedding: list[float],
        llm_model: str,
        embedding_model_version: str,
        namespace: str,
        now: datetime,
    ) -> list[tuple[CacheEntry, float]]:
        dialect_name = db.bind.dialect.name if db.bind is not None else "sqlite"

        base_filters = [
            CacheEntry.llm_model == llm_model,
            CacheEntry.embedding_model_version == embedding_model_version,
            CacheEntry.namespace == namespace,
            CacheEntry.is_valid.is_(True),
            (CacheEntry.expires_at.is_(None)) | (CacheEntry.expires_at > now),
        ]

        if dialect_name == "postgresql":
            # Native pgvector cosine distance (<=>) with explicit Vector bind type
            from pgvector.sqlalchemy import Vector
            from sqlalchemy import Float, bindparam

            qvec_param = bindparam("qvec", value=list(query_embedding), type_=Vector(len(query_embedding)))
            distance_expr = CacheEntry.embedding.op("<=>", return_type=Float)(qvec_param).label("distance")
            stmt = (
                select(CacheEntry, distance_expr)
                .where(*base_filters)
                .order_by(distance_expr.asc())
                .limit(self.top_k)
            )
            rows = db.execute(stmt).all()
            return [(row[0], max(0.0, min(1.0, 1.0 - float(row[1])))) for row in rows]

        # SQLite fallback for local unit tests only
        stmt = select(CacheEntry).where(*base_filters)
        entries = db.execute(stmt).scalars().all()
        if not entries:
            return []

        q_vec = np.asarray(query_embedding, dtype=np.float32)
        q_norm = float(np.linalg.norm(q_vec))
        if q_norm == 0.0:
            return []

        scored: list[tuple[CacheEntry, float]] = []
        for entry in entries:
            c_vec = np.asarray(entry.embedding, dtype=np.float32)
            c_norm = float(np.linalg.norm(c_vec))
            if c_norm == 0.0:
                continue
            sim = float(np.dot(q_vec, c_vec) / (q_norm * c_norm))
            scored.append((entry, max(0.0, min(1.0, sim))))

        scored.sort(key=lambda pair: pair[1], reverse=True)
        return scored[: self.top_k]

    def _record_hit(self, db: Session, entry_id: str, now: datetime) -> None:
        try:
            db.execute(
                update(CacheEntry)
                .where(CacheEntry.id == entry_id)
                .values(hit_count=CacheEntry.hit_count + 1, last_accessed_at=now)
            )
            db.commit()
        except SQLAlchemyError:
            db.rollback()

    def store(
        self,
        db: Session,
        query_text: str,
        response_text: str,
        query_embedding: list[float],
        llm_model: str,
        embedding_model_version: str,
        namespace: str = "default",
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
    ) -> CacheEntry | None:
        """Persist a new cache entry safely with deduplication and LRU eviction."""
        norm_query = normalize_query(query_text)
        q_hash = compute_query_hash(norm_query)
        now = _utcnow()
        expires_at = (now + timedelta(seconds=self.ttl_seconds)) if self.ttl_seconds > 0 else None

        entry = CacheEntry(
            query_text=query_text.strip(),
            normalized_query=norm_query,
            query_hash=q_hash,
            response_text=response_text,
            embedding=query_embedding,
            llm_model=llm_model,
            embedding_model_version=embedding_model_version,
            namespace=namespace,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            is_valid=True,
            hit_count=0,
            created_at=now,
            last_accessed_at=now,
            expires_at=expires_at,
        )

        try:
            db.add(entry)
            db.commit()
            db.refresh(entry)
            self._enforce_capacity(db)
            return entry
        except IntegrityError:
            # Concurrent insert of the same exact query — safely fetch existing row
            db.rollback()
            existing = db.execute(
                select(CacheEntry).where(
                    CacheEntry.query_hash == q_hash,
                    CacheEntry.llm_model == llm_model,
                    CacheEntry.embedding_model_version == embedding_model_version,
                    CacheEntry.namespace == namespace,
                )
            ).scalar_one_or_none()
            if existing is not None:
                existing.response_text = response_text
                existing.is_valid = True
                existing.expires_at = expires_at
                existing.last_accessed_at = now
                db.commit()
            return existing
        except SQLAlchemyError as exc:
            logger.warning("Database error during cache store: %s", type(exc).__name__)
            db.rollback()
            return None

    def _enforce_capacity(self, db: Session) -> int:
        """Delete expired rows first, then evict least-recently-used rows if over limit."""
        now = _utcnow()
        removed = 0
        try:
            expired_res = db.execute(
                delete(CacheEntry)
                .where(CacheEntry.expires_at.is_not(None), CacheEntry.expires_at <= now)
                .execution_options(synchronize_session=False)
            )
            removed += expired_res.rowcount or 0

            total = db.execute(select(func.count(CacheEntry.id))).scalar_one()
            if total > self.max_entries:
                excess = total - self.max_entries
                evict_ids = (
                    db.execute(
                        select(CacheEntry.id)
                        .order_by(CacheEntry.last_accessed_at.asc(), CacheEntry.created_at.asc())
                        .limit(excess)
                    )
                    .scalars()
                    .all()
                )
                if evict_ids:
                    res = db.execute(delete(CacheEntry).where(CacheEntry.id.in_(evict_ids)))
                    removed += res.rowcount or 0
            db.commit()
        except SQLAlchemyError:
            db.rollback()
        return removed

    def purge_expired(self, db: Session) -> int:
        now = _utcnow()
        res = db.execute(
            delete(CacheEntry)
            .where(CacheEntry.expires_at.is_not(None), CacheEntry.expires_at <= now)
            .execution_options(synchronize_session=False)
        )
        db.commit()
        return res.rowcount or 0

    def invalidate_entry(self, db: Session, entry_id: str) -> bool:
        res = db.execute(update(CacheEntry).where(CacheEntry.id == entry_id).values(is_valid=False))
        db.commit()
        return (res.rowcount or 0) > 0

    def clear(self, db: Session, namespace: str | None = None) -> int:
        stmt = delete(CacheEntry)
        if namespace:
            stmt = stmt.where(CacheEntry.namespace == namespace)
        res = db.execute(stmt)
        db.commit()
        return res.rowcount or 0
