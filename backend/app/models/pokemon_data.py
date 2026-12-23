from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class DatasetVersion(Base):
    __tablename__ = "dataset_versions"
    __table_args__ = (
        Index(
            "uq_dataset_versions_single_active",
            "is_active",
            unique=True,
            postgresql_where=text("is_active = true"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    version: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    retrieved_at: Mapped[date] = mapped_column(Date, nullable=False)
    source_checksum: Mapped[str] = mapped_column(String(128), nullable=False)
    manifest: Mapped[dict] = mapped_column(JSONB, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Type(Base):
    __tablename__ = "types"

    dataset_version_id: Mapped[int] = mapped_column(
        ForeignKey("dataset_versions.id", ondelete="CASCADE"), primary_key=True
    )
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    pokeapi_id: Mapped[int] = mapped_column(Integer, nullable=False)


class TypeMatchup(Base):
    __tablename__ = "type_matchups"
    __table_args__ = (
        ForeignKeyConstraint(
            ["dataset_version_id", "attacking_type_id"],
            ["types.dataset_version_id", "types.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["dataset_version_id", "defending_type_id"],
            ["types.dataset_version_id", "types.id"],
            ondelete="CASCADE",
        ),
    )

    dataset_version_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    attacking_type_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    defending_type_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    damage_multiplier: Mapped[Decimal] = mapped_column(Numeric(4, 2), nullable=False)


class PokemonForm(Base):
    __tablename__ = "pokemon_forms"

    dataset_version_id: Mapped[int] = mapped_column(
        ForeignKey("dataset_versions.id", ondelete="CASCADE"), primary_key=True
    )
    id: Mapped[str] = mapped_column(String(96), primary_key=True)
    pokeapi_pokemon_id: Mapped[int] = mapped_column(Integer, nullable=False)
    pokeapi_form_id: Mapped[int] = mapped_column(Integer, nullable=False)
    species_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    national_dex_number: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    generation: Mapped[int] = mapped_column(Integer, nullable=False)
    species_name: Mapped[str] = mapped_column(String(96), nullable=False)
    display_name: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    form_name: Mapped[str | None] = mapped_column(String(96), nullable=True)
    category: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    is_battle_only: Mapped[bool] = mapped_column(Boolean, nullable=False)
    is_legendary: Mapped[bool] = mapped_column(Boolean, nullable=False)
    is_mythical: Mapped[bool] = mapped_column(Boolean, nullable=False)
    abilities_status: Mapped[str] = mapped_column(String(32), nullable=False)
    hp: Mapped[int] = mapped_column(Integer, nullable=False)
    attack: Mapped[int] = mapped_column(Integer, nullable=False)
    defense: Mapped[int] = mapped_column(Integer, nullable=False)
    sp_attack: Mapped[int] = mapped_column(Integer, nullable=False)
    sp_defense: Mapped[int] = mapped_column(Integer, nullable=False)
    speed: Mapped[int] = mapped_column(Integer, nullable=False)
    official_artwork_url: Mapped[str | None] = mapped_column(String(512), nullable=True)


class PokemonType(Base):
    __tablename__ = "pokemon_types"
    __table_args__ = (
        ForeignKeyConstraint(
            ["dataset_version_id", "pokemon_id"],
            ["pokemon_forms.dataset_version_id", "pokemon_forms.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["dataset_version_id", "type_id"],
            ["types.dataset_version_id", "types.id"],
            ondelete="CASCADE",
        ),
    )

    dataset_version_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pokemon_id: Mapped[str] = mapped_column(String(96), primary_key=True)
    slot: Mapped[int] = mapped_column(Integer, primary_key=True)
    type_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)


class Ability(Base):
    __tablename__ = "abilities"

    dataset_version_id: Mapped[int] = mapped_column(
        ForeignKey("dataset_versions.id", ondelete="CASCADE"), primary_key=True
    )
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    pokeapi_id: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str | None] = mapped_column(String(96), nullable=True)
    generation: Mapped[int] = mapped_column(Integer, nullable=False)
    is_main_series: Mapped[bool] = mapped_column(Boolean, nullable=False)
    short_effect: Mapped[str | None] = mapped_column(Text, nullable=True)


class PokemonAbility(Base):
    __tablename__ = "pokemon_abilities"
    __table_args__ = (
        ForeignKeyConstraint(
            ["dataset_version_id", "pokemon_id"],
            ["pokemon_forms.dataset_version_id", "pokemon_forms.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["dataset_version_id", "ability_id"],
            ["abilities.dataset_version_id", "abilities.id"],
            ondelete="CASCADE",
        ),
    )

    dataset_version_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pokemon_id: Mapped[str] = mapped_column(String(96), primary_key=True)
    slot: Mapped[int] = mapped_column(Integer, primary_key=True)
    ability_id: Mapped[str] = mapped_column(String(64), nullable=False)
    is_hidden: Mapped[bool] = mapped_column(Boolean, nullable=False)


class MegaEvolution(Base):
    __tablename__ = "mega_evolutions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["dataset_version_id", "pokemon_id"],
            ["pokemon_forms.dataset_version_id", "pokemon_forms.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["dataset_version_id", "base_pokemon_id"],
            ["pokemon_forms.dataset_version_id", "pokemon_forms.id"],
            ondelete="CASCADE",
        ),
    )

    dataset_version_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pokemon_id: Mapped[str] = mapped_column(String(96), primary_key=True)
    base_pokemon_id: Mapped[str] = mapped_column(String(96), nullable=False, index=True)
    required_item: Mapped[str | None] = mapped_column(String(96), nullable=True)
    required_move: Mapped[str | None] = mapped_column(String(96), nullable=True)
    base_link_source: Mapped[str] = mapped_column(String(64), nullable=False)


class Move(Base):
    __tablename__ = "moves"
    __table_args__ = (
        ForeignKeyConstraint(
            ["dataset_version_id", "type_id"],
            ["types.dataset_version_id", "types.id"],
            ondelete="CASCADE",
        ),
    )

    dataset_version_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    pokeapi_id: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(96), nullable=False)
    type_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    damage_class: Mapped[str] = mapped_column(String(32), nullable=False)
    power: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pp: Mapped[int | None] = mapped_column(Integer, nullable=True)
    accuracy: Mapped[int | None] = mapped_column(Integer, nullable=True)
    priority: Mapped[int] = mapped_column(Integer, nullable=False)
    champions_overrides: Mapped[dict | None] = mapped_column(JSONB, nullable=True)


class PokemonChampionsMove(Base):
    __tablename__ = "pokemon_champions_moves"
    __table_args__ = (
        ForeignKeyConstraint(
            ["dataset_version_id", "pokemon_id"],
            ["pokemon_forms.dataset_version_id", "pokemon_forms.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["dataset_version_id", "move_id"],
            ["moves.dataset_version_id", "moves.id"],
            ondelete="CASCADE",
        ),
    )

    dataset_version_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pokemon_id: Mapped[str] = mapped_column(String(96), primary_key=True)
    move_id: Mapped[str] = mapped_column(String(64), primary_key=True)


class PokemonEligibility(Base):
    __tablename__ = "pokemon_eligibility"
    __table_args__ = (
        ForeignKeyConstraint(
            ["dataset_version_id", "pokemon_id"],
            ["pokemon_forms.dataset_version_id", "pokemon_forms.id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint(
            "dataset_version_id",
            "pokemon_id",
            "ruleset",
            name="uq_eligibility_version_pokemon_ruleset",
        ),
        CheckConstraint(
            "source_id IS NOT NULL OR source_url IS NOT NULL",
            name="ck_eligibility_source_provenance",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dataset_version_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    pokemon_id: Mapped[str] = mapped_column(String(96), nullable=False, index=True)
    ruleset: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    confidence: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    verification: Mapped[str] = mapped_column(String(64), nullable=False)
    source_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    source_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    showdown_id: Mapped[str | None] = mapped_column(String(96), nullable=True)
    showdown_tier: Mapped[str | None] = mapped_column(String(32), nullable=True)
    restrictions: Mapped[str | None] = mapped_column(Text, nullable=True)


class ChampionshipResult(Base):
    __tablename__ = "championship_results"
    __table_args__ = (
        UniqueConstraint(
            "dataset_version_id",
            "event_id",
            "division",
            "placement",
            "player",
            name="uq_championship_result_natural",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dataset_version_id: Mapped[int] = mapped_column(
        ForeignKey("dataset_versions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    event_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    event_name: Mapped[str] = mapped_column(String(256), nullable=False)
    event_dates: Mapped[str | None] = mapped_column(String(128), nullable=True)
    ruleset: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    division: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    placement: Mapped[int] = mapped_column(Integer, nullable=False)
    player: Mapped[str] = mapped_column(String(128), nullable=False)
    record: Mapped[str | None] = mapped_column(String(64), nullable=True)
    team_pokemon_ids: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    team_status: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    country: Mapped[str | None] = mapped_column(String(64), nullable=True)


class CompetitiveStat(Base):
    __tablename__ = "competitive_stats"
    __table_args__ = (
        ForeignKeyConstraint(
            ["dataset_version_id", "pokemon_id"],
            ["pokemon_forms.dataset_version_id", "pokemon_forms.id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint(
            "dataset_version_id",
            "pokemon_id",
            "ruleset",
            "source_id",
            "grouping",
            "period_label",
            name="uq_competitive_stat_natural",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dataset_version_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    pokemon_id: Mapped[str] = mapped_column(String(96), nullable=False, index=True)
    ruleset: Mapped[str] = mapped_column(String(64), nullable=False)
    source_id: Mapped[str] = mapped_column(String(128), nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    grouping: Mapped[str] = mapped_column(String(64), nullable=False)
    period_label: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    usage_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 3), nullable=True)
    win_rate_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 3), nullable=True)
    top_cut_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 3), nullable=True)
    championship_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 3), nullable=True)
    sample_size: Mapped[int | None] = mapped_column(Integer, nullable=True)
