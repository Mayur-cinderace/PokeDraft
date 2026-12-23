"""Feature 3: Pokemon valuation engine (valuation_versions, pokemon_valuations).

Revision ID: 0003_feature_3_valuation
Revises: 0002_feature_2_pokemon_data
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0003_feature_3_valuation"
down_revision: str | Sequence[str] | None = "0002_feature_2_pokemon_data"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "valuation_versions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("dataset_version_id", sa.Integer(), nullable=False),
        sa.Column("ruleset", sa.String(length=64), nullable=False),
        sa.Column("formula_version", sa.String(length=32), nullable=False),
        sa.Column("config", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["dataset_version_id"], ["dataset_versions.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "id", "dataset_version_id", name="uq_valuation_versions_id_dataset_version"
        ),
    )
    op.create_index(
        "ix_valuation_versions_dataset_version_id", "valuation_versions", ["dataset_version_id"]
    )
    op.create_index("ix_valuation_versions_ruleset", "valuation_versions", ["ruleset"])
    op.create_index(
        "uq_valuation_versions_single_active",
        "valuation_versions",
        ["dataset_version_id", "ruleset"],
        unique=True,
        postgresql_where=sa.text("is_active = true"),
    )

    op.create_table(
        "pokemon_valuations",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("valuation_version_id", sa.Integer(), nullable=False),
        sa.Column("dataset_version_id", sa.Integer(), nullable=False),
        sa.Column("pokemon_id", sa.String(length=96), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("score", sa.Numeric(precision=8, scale=6), nullable=True),
        sa.Column("percentile", sa.Numeric(precision=8, scale=6), nullable=True),
        sa.Column("base_bid", sa.Integer(), nullable=True),
        sa.Column("raw_metrics", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("normalized_metrics", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("effective_weights", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("data_coverage", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("source_provenance", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.CheckConstraint(
            "base_bid IS NULL OR (base_bid >= 10 AND base_bid <= 150 AND base_bid % 5 = 0)",
            name="ck_pokemon_valuations_base_bid",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_version_id", "pokemon_id"],
            ["pokemon_forms.dataset_version_id", "pokemon_forms.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["valuation_version_id", "dataset_version_id"],
            ["valuation_versions.id", "valuation_versions.dataset_version_id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "valuation_version_id", "pokemon_id", name="uq_pokemon_valuations_version_pokemon"
        ),
    )
    op.create_index(
        "ix_pokemon_valuations_dataset_version_id", "pokemon_valuations", ["dataset_version_id"]
    )
    op.create_index("ix_pokemon_valuations_pokemon_id", "pokemon_valuations", ["pokemon_id"])
    op.create_index("ix_pokemon_valuations_status", "pokemon_valuations", ["status"])
    op.create_index(
        "ix_pokemon_valuations_valuation_version_id",
        "pokemon_valuations",
        ["valuation_version_id"],
    )


def downgrade() -> None:
    op.drop_table("pokemon_valuations")
    op.drop_table("valuation_versions")
