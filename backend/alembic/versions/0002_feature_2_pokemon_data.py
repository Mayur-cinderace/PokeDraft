"""Feature 2: Pokemon data foundation (13 tables).

Revision ID: 0002_feature_2_pokemon_data
Revises: 0001_baseline
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0002_feature_2_pokemon_data"
down_revision: str | Sequence[str] | None = "0001_baseline"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "dataset_versions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("version", sa.String(length=64), nullable=False),
        sa.Column("retrieved_at", sa.Date(), nullable=False),
        sa.Column("source_checksum", sa.String(length=128), nullable=False),
        sa.Column("manifest", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("version"),
    )
    op.create_index(
        "uq_dataset_versions_single_active",
        "dataset_versions",
        ["is_active"],
        unique=True,
        postgresql_where=sa.text("is_active = true"),
    )

    op.create_table(
        "types",
        sa.Column("dataset_version_id", sa.Integer(), nullable=False),
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("pokeapi_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["dataset_version_id"], ["dataset_versions.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("dataset_version_id", "id"),
    )

    op.create_table(
        "type_matchups",
        sa.Column("dataset_version_id", sa.Integer(), nullable=False),
        sa.Column("attacking_type_id", sa.String(length=32), nullable=False),
        sa.Column("defending_type_id", sa.String(length=32), nullable=False),
        sa.Column("damage_multiplier", sa.Numeric(precision=4, scale=2), nullable=False),
        sa.ForeignKeyConstraint(
            ["dataset_version_id", "attacking_type_id"],
            ["types.dataset_version_id", "types.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_version_id", "defending_type_id"],
            ["types.dataset_version_id", "types.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("dataset_version_id", "attacking_type_id", "defending_type_id"),
    )

    op.create_table(
        "pokemon_forms",
        sa.Column("dataset_version_id", sa.Integer(), nullable=False),
        sa.Column("id", sa.String(length=96), nullable=False),
        sa.Column("pokeapi_pokemon_id", sa.Integer(), nullable=False),
        sa.Column("pokeapi_form_id", sa.Integer(), nullable=False),
        sa.Column("species_id", sa.String(length=64), nullable=False),
        sa.Column("national_dex_number", sa.Integer(), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("species_name", sa.String(length=96), nullable=False),
        sa.Column("display_name", sa.String(length=128), nullable=False),
        sa.Column("form_name", sa.String(length=96), nullable=True),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("is_battle_only", sa.Boolean(), nullable=False),
        sa.Column("is_legendary", sa.Boolean(), nullable=False),
        sa.Column("is_mythical", sa.Boolean(), nullable=False),
        sa.Column("abilities_status", sa.String(length=32), nullable=False),
        sa.Column("hp", sa.Integer(), nullable=False),
        sa.Column("attack", sa.Integer(), nullable=False),
        sa.Column("defense", sa.Integer(), nullable=False),
        sa.Column("sp_attack", sa.Integer(), nullable=False),
        sa.Column("sp_defense", sa.Integer(), nullable=False),
        sa.Column("speed", sa.Integer(), nullable=False),
        sa.Column("official_artwork_url", sa.String(length=512), nullable=True),
        sa.ForeignKeyConstraint(
            ["dataset_version_id"], ["dataset_versions.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("dataset_version_id", "id"),
    )
    op.create_index("ix_pokemon_forms_category", "pokemon_forms", ["category"])
    op.create_index("ix_pokemon_forms_display_name", "pokemon_forms", ["display_name"])
    op.create_index(
        "ix_pokemon_forms_national_dex_number", "pokemon_forms", ["national_dex_number"]
    )
    op.create_index("ix_pokemon_forms_species_id", "pokemon_forms", ["species_id"])

    op.create_table(
        "pokemon_types",
        sa.Column("dataset_version_id", sa.Integer(), nullable=False),
        sa.Column("pokemon_id", sa.String(length=96), nullable=False),
        sa.Column("slot", sa.Integer(), nullable=False),
        sa.Column("type_id", sa.String(length=32), nullable=True),
        sa.ForeignKeyConstraint(
            ["dataset_version_id", "pokemon_id"],
            ["pokemon_forms.dataset_version_id", "pokemon_forms.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_version_id", "type_id"],
            ["types.dataset_version_id", "types.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("dataset_version_id", "pokemon_id", "slot"),
    )
    op.create_index("ix_pokemon_types_type_id", "pokemon_types", ["type_id"])

    op.create_table(
        "abilities",
        sa.Column("dataset_version_id", sa.Integer(), nullable=False),
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("pokeapi_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=96), nullable=True),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("is_main_series", sa.Boolean(), nullable=False),
        sa.Column("short_effect", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["dataset_version_id"], ["dataset_versions.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("dataset_version_id", "id"),
    )

    op.create_table(
        "pokemon_abilities",
        sa.Column("dataset_version_id", sa.Integer(), nullable=False),
        sa.Column("pokemon_id", sa.String(length=96), nullable=False),
        sa.Column("slot", sa.Integer(), nullable=False),
        sa.Column("ability_id", sa.String(length=64), nullable=False),
        sa.Column("is_hidden", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(
            ["dataset_version_id", "ability_id"],
            ["abilities.dataset_version_id", "abilities.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_version_id", "pokemon_id"],
            ["pokemon_forms.dataset_version_id", "pokemon_forms.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("dataset_version_id", "pokemon_id", "slot"),
    )

    op.create_table(
        "mega_evolutions",
        sa.Column("dataset_version_id", sa.Integer(), nullable=False),
        sa.Column("pokemon_id", sa.String(length=96), nullable=False),
        sa.Column("base_pokemon_id", sa.String(length=96), nullable=False),
        sa.Column("required_item", sa.String(length=96), nullable=True),
        sa.Column("required_move", sa.String(length=96), nullable=True),
        sa.Column("base_link_source", sa.String(length=64), nullable=False),
        sa.ForeignKeyConstraint(
            ["dataset_version_id", "base_pokemon_id"],
            ["pokemon_forms.dataset_version_id", "pokemon_forms.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_version_id", "pokemon_id"],
            ["pokemon_forms.dataset_version_id", "pokemon_forms.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("dataset_version_id", "pokemon_id"),
    )
    op.create_index("ix_mega_evolutions_base_pokemon_id", "mega_evolutions", ["base_pokemon_id"])

    op.create_table(
        "moves",
        sa.Column("dataset_version_id", sa.Integer(), nullable=False),
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("pokeapi_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=96), nullable=False),
        sa.Column("type_id", sa.String(length=32), nullable=True),
        sa.Column("damage_class", sa.String(length=32), nullable=False),
        sa.Column("power", sa.Integer(), nullable=True),
        sa.Column("pp", sa.Integer(), nullable=True),
        sa.Column("accuracy", sa.Integer(), nullable=True),
        sa.Column("priority", sa.Integer(), nullable=False),
        sa.Column("champions_overrides", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.ForeignKeyConstraint(
            ["dataset_version_id", "type_id"],
            ["types.dataset_version_id", "types.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("dataset_version_id", "id"),
    )

    op.create_table(
        "pokemon_champions_moves",
        sa.Column("dataset_version_id", sa.Integer(), nullable=False),
        sa.Column("pokemon_id", sa.String(length=96), nullable=False),
        sa.Column("move_id", sa.String(length=64), nullable=False),
        sa.ForeignKeyConstraint(
            ["dataset_version_id", "move_id"],
            ["moves.dataset_version_id", "moves.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_version_id", "pokemon_id"],
            ["pokemon_forms.dataset_version_id", "pokemon_forms.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("dataset_version_id", "pokemon_id", "move_id"),
    )

    op.create_table(
        "pokemon_eligibility",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("dataset_version_id", sa.Integer(), nullable=False),
        sa.Column("pokemon_id", sa.String(length=96), nullable=False),
        sa.Column("ruleset", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("confidence", sa.String(length=32), nullable=False),
        sa.Column("verification", sa.String(length=64), nullable=False),
        sa.Column("source_id", sa.String(length=128), nullable=True),
        sa.Column("source_url", sa.String(length=512), nullable=True),
        sa.Column("showdown_id", sa.String(length=96), nullable=True),
        sa.Column("showdown_tier", sa.String(length=32), nullable=True),
        sa.Column("restrictions", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "source_id IS NOT NULL OR source_url IS NOT NULL",
            name="ck_eligibility_source_provenance",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_version_id", "pokemon_id"],
            ["pokemon_forms.dataset_version_id", "pokemon_forms.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "dataset_version_id",
            "pokemon_id",
            "ruleset",
            name="uq_eligibility_version_pokemon_ruleset",
        ),
    )
    op.create_index("ix_pokemon_eligibility_confidence", "pokemon_eligibility", ["confidence"])
    op.create_index(
        "ix_pokemon_eligibility_dataset_version_id", "pokemon_eligibility", ["dataset_version_id"]
    )
    op.create_index("ix_pokemon_eligibility_pokemon_id", "pokemon_eligibility", ["pokemon_id"])

    op.create_table(
        "championship_results",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("dataset_version_id", sa.Integer(), nullable=False),
        sa.Column("event_id", sa.String(length=128), nullable=False),
        sa.Column("event_name", sa.String(length=256), nullable=False),
        sa.Column("event_dates", sa.String(length=128), nullable=True),
        sa.Column("ruleset", sa.String(length=64), nullable=False),
        sa.Column("division", sa.String(length=64), nullable=False),
        sa.Column("placement", sa.Integer(), nullable=False),
        sa.Column("player", sa.String(length=128), nullable=False),
        sa.Column("record", sa.String(length=64), nullable=True),
        sa.Column("team_pokemon_ids", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("team_status", sa.String(length=64), nullable=True),
        sa.Column("source_url", sa.String(length=512), nullable=True),
        sa.Column("country", sa.String(length=64), nullable=True),
        sa.ForeignKeyConstraint(
            ["dataset_version_id"], ["dataset_versions.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "dataset_version_id",
            "event_id",
            "division",
            "placement",
            "player",
            name="uq_championship_result_natural",
        ),
    )
    op.create_index(
        "ix_championship_results_dataset_version_id", "championship_results", ["dataset_version_id"]
    )
    op.create_index("ix_championship_results_event_id", "championship_results", ["event_id"])
    op.create_index("ix_championship_results_ruleset", "championship_results", ["ruleset"])

    op.create_table(
        "competitive_stats",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("dataset_version_id", sa.Integer(), nullable=False),
        sa.Column("pokemon_id", sa.String(length=96), nullable=False),
        sa.Column("ruleset", sa.String(length=64), nullable=False),
        sa.Column("source_id", sa.String(length=128), nullable=False),
        sa.Column("source_url", sa.String(length=512), nullable=True),
        sa.Column("grouping", sa.String(length=64), nullable=False),
        sa.Column("period_label", sa.String(length=64), nullable=False),
        sa.Column("usage_pct", sa.Numeric(precision=6, scale=3), nullable=True),
        sa.Column("win_rate_pct", sa.Numeric(precision=6, scale=3), nullable=True),
        sa.Column("top_cut_pct", sa.Numeric(precision=6, scale=3), nullable=True),
        sa.Column("championship_pct", sa.Numeric(precision=6, scale=3), nullable=True),
        sa.Column("sample_size", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(
            ["dataset_version_id", "pokemon_id"],
            ["pokemon_forms.dataset_version_id", "pokemon_forms.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "dataset_version_id",
            "pokemon_id",
            "ruleset",
            "source_id",
            "grouping",
            "period_label",
            name="uq_competitive_stat_natural",
        ),
    )
    op.create_index(
        "ix_competitive_stats_dataset_version_id", "competitive_stats", ["dataset_version_id"]
    )
    op.create_index("ix_competitive_stats_pokemon_id", "competitive_stats", ["pokemon_id"])


def downgrade() -> None:
    op.drop_table("competitive_stats")
    op.drop_table("championship_results")
    op.drop_table("pokemon_eligibility")
    op.drop_table("pokemon_champions_moves")
    op.drop_table("moves")
    op.drop_table("mega_evolutions")
    op.drop_table("pokemon_abilities")
    op.drop_table("abilities")
    op.drop_table("pokemon_types")
    op.drop_table("pokemon_forms")
    op.drop_table("type_matchups")
    op.drop_table("types")
    op.drop_table("dataset_versions")
