"""Random battles: no room or auction, owned by a secret kept in the player's browser."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0012_random_battles"
down_revision = "0011_live_battles"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "random_battles",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("owner_hash", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("seed", sa.Integer, nullable=False),
        sa.Column("rerolls", sa.Integer, nullable=False),
        sa.Column("sides", postgresql.JSONB, nullable=False),
        sa.Column("inputs", postgresql.JSONB, nullable=False),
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
    op.create_index("ix_random_battles_owner", "random_battles", ["owner_hash"])
    op.create_index(
        "uq_random_battles_live",
        "random_battles",
        ["owner_hash"],
        unique=True,
        postgresql_where=sa.text("status = 'live'"),
    )


def downgrade() -> None:
    op.drop_table("random_battles")
