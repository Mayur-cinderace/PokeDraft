"""Battle team selections and match history."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0009_battles"
down_revision = "0008_flat_opening_bid"
branch_labels = None
depends_on = None


def _auction_fk() -> sa.ForeignKey:
    return sa.ForeignKey("auction_sessions.id", ondelete="CASCADE")


def upgrade() -> None:
    op.create_table(
        "battle_teams",
        sa.Column("auction_id", postgresql.UUID(as_uuid=True), _auction_fk(), primary_key=True),
        sa.Column("player_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("pokemon_ids", postgresql.JSONB, nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_table(
        "battle_matches",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("auction_id", postgresql.UUID(as_uuid=True), _auction_fk(), nullable=False),
        sa.Column("format", sa.String(64), nullable=False),
        sa.Column("seed", sa.Integer, nullable=False),
        sa.Column("sides", postgresql.JSONB, nullable=False),
        sa.Column("winner", sa.String(64)),
        sa.Column("turns", sa.Integer, nullable=False),
        sa.Column("log", postgresql.JSONB, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.clock_timestamp(),
        ),
    )
    op.create_index("ix_battle_matches_auction_id", "battle_matches", ["auction_id"])


def downgrade() -> None:
    op.drop_table("battle_matches")
    op.drop_table("battle_teams")
