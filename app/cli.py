"""CLI helper for safe database initialization and API key provisioning."""

import argparse

from sqlalchemy import text

from app.config import get_settings
from app.db.base import Base
from app.db.models import ApiKey
from app.db.session import get_engine, get_session_factory
from app.security.auth import generate_api_key, hash_api_key


def init_db() -> None:
    engine = get_engine()
    if engine.dialect.name == "postgresql":
        with engine.begin() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.create_all(bind=engine)
    print("Database initialized successfully.")


def create_key(name: str, rpm: int | None, daily_req: int | None, daily_llm: int | None) -> None:
    settings = get_settings()
    raw = generate_api_key()
    key_hash = hash_api_key(raw, settings.api_key_pepper)
    session_factory = get_session_factory()
    with session_factory() as db:
        record = ApiKey(
            name=name,
            key_prefix=raw[:10],
            key_hash=key_hash,
            is_active=True,
            rpm_limit=rpm,
            daily_request_quota=daily_req,
            daily_llm_quota=daily_llm,
        )
        db.add(record)
        db.commit()
    print(f"Created API key for '{name}' (prefix: {raw[:10]})")
    print(f"API_KEY (shown once, store securely): {raw}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Semantic Cache API Admin CLI")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init-db", help="Enable pgvector extension and create tables")

    key_p = sub.add_parser("create-key", help="Generate and store a hashed API key")
    key_p.add_argument("--name", required=True)
    key_p.add_argument("--rpm", type=int, default=None)
    key_p.add_argument("--daily-requests", type=int, default=None)
    key_p.add_argument("--daily-llm", type=int, default=None)

    args = parser.parse_args()
    if args.command == "init-db":
        init_db()
    elif args.command == "create-key":
        create_key(args.name, args.rpm, args.daily_requests, args.daily_llm)


if __name__ == "__main__":
    main()
