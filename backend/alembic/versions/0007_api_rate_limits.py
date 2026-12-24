"""Persist API rate-limit counters.

Revision ID: 0007_api_rate_limits
Revises: 0006_feature_6_ai_bidding
"""

import sqlalchemy as sa

from alembic import op

revision = "0007_api_rate_limits"
down_revision = "0006_feature_6_ai_bidding"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "api_rate_limits",
        sa.Column("scope", sa.String(length=24), nullable=False),
        sa.Column("client_ip", sa.String(length=64), nullable=False),
        sa.Column("window_started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("request_count", sa.Integer(), nullable=False),
        sa.CheckConstraint("request_count >= 1", name="ck_api_rate_limits_count"),
        sa.PrimaryKeyConstraint("scope", "client_ip"),
    )
    op.create_index(
        "ix_api_rate_limits_window_started",
        "api_rate_limits",
        ["window_started_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_api_rate_limits_window_started", table_name="api_rate_limits")
    op.drop_table("api_rate_limits")
