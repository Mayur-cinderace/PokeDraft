"""Full battle sets (moves, ability, item, nature, stat points) per team."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0010_battle_team_sets"
down_revision = "0009_battles"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("battle_teams", sa.Column("sets", postgresql.JSONB, nullable=True))


def downgrade() -> None:
    op.drop_column("battle_teams", "sets")
