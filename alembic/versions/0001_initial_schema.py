"""Initial schema with pgvector extension, cache_entries, api_keys, request_metrics.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-12
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"

    if is_pg:
        op.execute("CREATE EXTENSION IF NOT EXISTS vector;")

    op.create_table(
        "cache_entries",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("query_text", sa.Text(), nullable=False),
        sa.Column("normalized_query", sa.Text(), nullable=False),
        sa.Column("query_hash", sa.String(length=64), nullable=False),
        sa.Column("response_text", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(384) if is_pg else sa.Text(), nullable=False),
        sa.Column("llm_model", sa.String(length=128), nullable=False),
        sa.Column("embedding_model_version", sa.String(length=128), nullable=False),
        sa.Column("namespace", sa.String(length=64), nullable=False, server_default="default"),
        sa.Column("prompt_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("completion_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_valid", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("hit_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_accessed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint(
            "query_hash",
            "llm_model",
            "embedding_model_version",
            "namespace",
            name="uq_cache_exact_key",
        ),
    )
    op.create_index("ix_cache_entries_query_hash", "cache_entries", ["query_hash"])
    op.create_index("ix_cache_entries_llm_model", "cache_entries", ["llm_model"])
    op.create_index("ix_cache_entries_embedding_model_version", "cache_entries", ["embedding_model_version"])
    op.create_index("ix_cache_entries_namespace", "cache_entries", ["namespace"])
    op.create_index("ix_cache_entries_is_valid", "cache_entries", ["is_valid"])
    op.create_index("ix_cache_entries_last_accessed_at", "cache_entries", ["last_accessed_at"])
    op.create_index("ix_cache_entries_expires_at", "cache_entries", ["expires_at"])
    op.create_index(
        "ix_cache_lookup",
        "cache_entries",
        ["namespace", "llm_model", "embedding_model_version", "is_valid"],
    )

    if is_pg:
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_cache_entries_embedding_hnsw "
            "ON cache_entries USING hnsw (embedding vector_cosine_ops);"
        )

    op.create_table(
        "api_keys",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("key_prefix", sa.String(length=16), nullable=False),
        sa.Column("key_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("rpm_limit", sa.Integer(), nullable=True),
        sa.Column("daily_request_quota", sa.Integer(), nullable=True),
        sa.Column("daily_llm_quota", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_api_keys_key_prefix", "api_keys", ["key_prefix"])
    op.create_index("ix_api_keys_key_hash", "api_keys", ["key_hash"])
    op.create_index("ix_api_keys_is_active", "api_keys", ["is_active"])

    op.create_table(
        "request_metrics",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("api_key_id", sa.String(length=36), nullable=True),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("similarity_score", sa.Float(), nullable=False, server_default="0"),
        sa.Column("latency_ms", sa.Float(), nullable=False, server_default="0"),
        sa.Column("tokens_saved", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("llm_model", sa.String(length=128), nullable=False, server_default=""),
        sa.Column("safety_bypassed", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_request_metrics_api_key_id", "request_metrics", ["api_key_id"])
    op.create_index("ix_request_metrics_source", "request_metrics", ["source"])
    op.create_index("ix_request_metrics_created_at", "request_metrics", ["created_at"])


def downgrade() -> None:
    op.drop_table("request_metrics")
    op.drop_table("api_keys")
    op.drop_table("cache_entries")
