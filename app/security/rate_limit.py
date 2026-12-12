"""Persistent, concurrency-safe rate limiter & quota guard backed by PostgreSQL.

Uses atomic conditional upserts on `usage_buckets` so counters survive:
- Application restarts
- Render Free spin-down / cold starts
- Multiple concurrent requests / workers

Enforces per API key:
- Requests per minute (RPM)
- Daily total request quota
- Daily Cloud LLM (cache-miss) call quota
"""

import logging
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import delete, text
from sqlalchemy.orm import Session

from app.db.models import UsageBucket

logger = logging.getLogger(__name__)


class PersistentRateLimiter:
    def __init__(
        self,
        requests_per_minute: int = 15,
        daily_request_quota: int = 200,
        daily_llm_quota: int = 50,
    ) -> None:
        self.rpm = requests_per_minute
        self.daily_request_quota = daily_request_quota
        self.daily_llm_quota = daily_llm_quota

    @staticmethod
    def _now_utc() -> datetime:
        return datetime.now(timezone.utc)

    @classmethod
    def _minute_key(cls, now: datetime) -> str:
        return now.strftime("%Y-%m-%dT%H:%M")

    @classmethod
    def _day_key(cls, now: datetime) -> str:
        return now.strftime("%Y-%m-%d")

    @staticmethod
    def _seconds_until_next_minute(now: datetime) -> int:
        return max(1, 60 - now.second)

    def _atomic_consume(
        self,
        db: Session,
        api_key_id: str,
        window_type: str,
        window_key: str,
        limit: int,
        now: datetime,
    ) -> bool:
        """Atomically increment bucket if below limit. Returns True if allowed, False if exhausted."""
        dialect = db.bind.dialect.name if db.bind is not None else "sqlite"

        if dialect == "postgresql":
            stmt = text(
                """
                INSERT INTO usage_buckets (api_key_id, window_type, window_key, count, updated_at)
                VALUES (:api_key_id, :window_type, :window_key, 1, :now)
                ON CONFLICT (api_key_id, window_type, window_key)
                DO UPDATE SET
                    count = usage_buckets.count + 1,
                    updated_at = EXCLUDED.updated_at
                WHERE usage_buckets.count < :limit
                RETURNING count
                """
            )
            row = db.execute(
                stmt,
                {
                    "api_key_id": api_key_id,
                    "window_type": window_type,
                    "window_key": window_key,
                    "limit": limit,
                    "now": now,
                },
            ).scalar_one_or_none()
            db.commit()
            return row is not None

        # SQLite atomic conditional upsert (for local unit tests)
        stmt = text(
            """
            INSERT INTO usage_buckets (api_key_id, window_type, window_key, count, updated_at)
            VALUES (:api_key_id, :window_type, :window_key, 1, :now)
            ON CONFLICT (api_key_id, window_type, window_key)
            DO UPDATE SET
                count = usage_buckets.count + 1,
                updated_at = excluded.updated_at
            WHERE usage_buckets.count < :limit
            """
        )
        res = db.execute(
            stmt,
            {
                "api_key_id": api_key_id,
                "window_type": window_type,
                "window_key": window_key,
                "limit": limit,
                "now": now,
            },
        )
        db.commit()
        return (res.rowcount or 0) > 0

    def check_request(
        self,
        db: Session,
        key_id: str,
        rpm_override: int | None = None,
        daily_quota_override: int | None = None,
    ) -> None:
        limit_rpm = rpm_override or self.rpm
        limit_daily = daily_quota_override or self.daily_request_quota
        now = self._now_utc()

        try:
            if not self._atomic_consume(db, key_id, "rpm", self._minute_key(now), limit_rpm, now):
                retry_after = self._seconds_until_next_minute(now)
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Rate limit exceeded ({limit_rpm} requests/minute).",
                    headers={"Retry-After": str(retry_after)},
                )

            if not self._atomic_consume(db, key_id, "daily_req", self._day_key(now), limit_daily, now):
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Daily request quota exceeded ({limit_daily} requests/day).",
                )
        except HTTPException:
            raise
        except Exception as exc:
            db.rollback()
            logger.error("Persistent rate limit check failed: %s", type(exc).__name__)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Rate limiting service temporarily unavailable.",
            ) from exc

    def check_and_consume_llm_quota(
        self,
        db: Session,
        key_id: str,
        daily_llm_override: int | None = None,
    ) -> None:
        limit = daily_llm_override or self.daily_llm_quota
        now = self._now_utc()

        try:
            allowed = self._atomic_consume(db, key_id, "daily_llm", self._day_key(now), limit, now)
        except Exception as exc:
            db.rollback()
            logger.error("Persistent LLM quota check failed: %s", type(exc).__name__)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Quota service temporarily unavailable.",
            ) from exc

        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=(
                    f"Daily Cloud LLM call quota exceeded ({limit} calls/day). "
                    "Repeated queries may still be served from cache."
                ),
            )

    def reset(self, db: Session | None = None) -> None:
        """Clear persisted usage buckets (used in tests only)."""
        if db is None:
            return
        db.execute(delete(UsageBucket).execution_options(synchronize_session=False))
        db.commit()


# Backwards-compatible alias
RateLimiter = PersistentRateLimiter
