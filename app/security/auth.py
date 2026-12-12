"""Security helpers for API key hashing, verification, and authentication."""

import hashlib
import hmac
import secrets
from datetime import datetime, timezone
from typing import Optional

from fastapi import Depends, HTTPException, Security, status
from fastapi.security import APIKeyHeader
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.models import ApiKey
from app.db.session import get_db

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)
admin_key_header = APIKeyHeader(name="X-Admin-Key", auto_error=False)


def generate_api_key(prefix: str = "sc") -> str:
    """Generate a high-entropy API key (returned once to the owner)."""
    return f"{prefix}_{secrets.token_urlsafe(32)}"


def hash_api_key(raw_key: str, pepper: str = "") -> str:
    """Compute a peppered SHA-256 hex digest of an API key."""
    return hmac.new(
        key=pepper.encode("utf-8"),
        msg=raw_key.encode("utf-8"),
        digestmod=hashlib.sha256,
    ).hexdigest()


def verify_api_key_constant_time(raw_key: str, stored_hash: str, pepper: str = "") -> bool:
    computed = hash_api_key(raw_key, pepper)
    return hmac.compare_digest(computed, stored_hash)


def authenticate_api_key(
    raw_key: Optional[str] = Security(api_key_header),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ApiKey:
    """Validate X-API-Key against hashed keys stored in PostgreSQL."""
    if not raw_key or len(raw_key) < 12:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid API key.",
        )

    key_hash = hash_api_key(raw_key, settings.api_key_pepper)
    record = db.execute(select(ApiKey).where(ApiKey.key_hash == key_hash)).scalar_one_or_none()

    if record is None or not record.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or revoked API key.",
        )

    if record.expires_at is not None and record.expires_at < datetime.now(timezone.utc):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API key has expired.",
        )

    record.last_used_at = datetime.now(timezone.utc)
    try:
        db.commit()
    except Exception:
        db.rollback()
    return record


def authenticate_admin(
    raw_admin_key: Optional[str] = Security(admin_key_header),
    settings: Settings = Depends(get_settings),
) -> bool:
    """Protect /admin/* endpoints with a dedicated admin key."""
    configured = settings.admin_api_key.strip()
    if not configured or len(configured) < 16:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Admin endpoints are disabled because ADMIN_API_KEY is not configured.",
        )
    if not raw_admin_key or not hmac.compare_digest(raw_admin_key, configured):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden: invalid admin credentials.",
        )
    return True
