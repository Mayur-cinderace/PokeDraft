from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ValuationVersion(Base):
    __tablename__ = "valuation_versions"
    __table_args__ = (
        UniqueConstraint(
            "id",
            "dataset_version_id",
            name="uq_valuation_versions_id_dataset_version",
        ),
        Index(
            "uq_valuation_versions_single_active",
            "dataset_version_id",
            "ruleset",
            unique=True,
            postgresql_where=text("is_active = true"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dataset_version_id: Mapped[int] = mapped_column(
        ForeignKey("dataset_versions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    ruleset: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    formula_version: Mapped[str] = mapped_column(String(32), nullable=False)
    config: Mapped[dict] = mapped_column(JSONB, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class PokemonValuation(Base):
    __tablename__ = "pokemon_valuations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["valuation_version_id", "dataset_version_id"],
            ["valuation_versions.id", "valuation_versions.dataset_version_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["dataset_version_id", "pokemon_id"],
            ["pokemon_forms.dataset_version_id", "pokemon_forms.id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint(
            "valuation_version_id",
            "pokemon_id",
            name="uq_pokemon_valuations_version_pokemon",
        ),
        CheckConstraint(
            "base_bid IS NULL OR (base_bid >= 10 AND base_bid <= 150 AND base_bid % 5 = 0)",
            name="ck_pokemon_valuations_base_bid",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    valuation_version_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    dataset_version_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    pokemon_id: Mapped[str] = mapped_column(String(96), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    score: Mapped[Decimal | None] = mapped_column(Numeric(8, 6), nullable=True)
    percentile: Mapped[Decimal | None] = mapped_column(Numeric(8, 6), nullable=True)
    base_bid: Mapped[int | None] = mapped_column(Integer, nullable=True)
    raw_metrics: Mapped[dict] = mapped_column(JSONB, nullable=False)
    normalized_metrics: Mapped[dict] = mapped_column(JSONB, nullable=False)
    effective_weights: Mapped[dict] = mapped_column(JSONB, nullable=False)
    data_coverage: Mapped[dict] = mapped_column(JSONB, nullable=False)
    source_provenance: Mapped[dict] = mapped_column(JSONB, nullable=False)
