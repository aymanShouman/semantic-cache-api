"""Add persistent usage_buckets table for restart-safe rate limiting & quotas.

Revision ID: 0002_usage_buckets
Revises: 0001_initial_schema
Create Date: 2026-12-12
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_usage_buckets"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "usage_buckets",
        sa.Column("api_key_id", sa.String(length=36), nullable=False),
        sa.Column("window_type", sa.String(length=24), nullable=False),
        sa.Column("window_key", sa.String(length=32), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("api_key_id", "window_type", "window_key", name="pk_usage_buckets"),
    )


def downgrade() -> None:
    op.drop_table("usage_buckets")
