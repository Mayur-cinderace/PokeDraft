"""Live battles against the AI: the owner, the recorded choices and whether it is still running."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0011_live_battles"
down_revision = "0010_battle_team_sets"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("battle_matches", sa.Column("player_id", postgresql.UUID(as_uuid=True)))
    op.add_column("battle_matches", sa.Column("inputs", postgresql.JSONB))
    op.add_column(
        "battle_matches",
        sa.Column("status", sa.String(16), nullable=False, server_default="finished"),
    )
    # One running battle per player, even if two requests arrive together.
    op.create_index(
        "uq_battle_matches_live",
        "battle_matches",
        ["auction_id", "player_id"],
        unique=True,
        postgresql_where=sa.text("status = 'live'"),
    )


def downgrade() -> None:
    op.drop_index("uq_battle_matches_live", table_name="battle_matches")
    for column in ("status", "inputs", "player_id"):
        op.drop_column("battle_matches", column)
