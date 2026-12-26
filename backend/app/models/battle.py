"""Battle tables. They only reference auction rows and never change them."""

from datetime import datetime
from uuid import UUID as UUIDValue
from uuid import uuid4

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class BattleTeam(Base):
    __tablename__ = "battle_teams"

    auction_id: Mapped[UUIDValue] = mapped_column(
        UUID(as_uuid=True), ForeignKey("auction_sessions.id", ondelete="CASCADE"), primary_key=True
    )
    player_id: Mapped[UUIDValue] = mapped_column(UUID(as_uuid=True), primary_key=True)
    pokemon_ids: Mapped[list] = mapped_column(JSONB, nullable=False)
    sets: Mapped[list | None] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class BattleMatch(Base):
    __tablename__ = "battle_matches"
    __table_args__ = (
        Index(
            "uq_battle_matches_live",
            "auction_id",
            "player_id",
            unique=True,
            postgresql_where=text("status = 'live'"),
        ),
    )

    id: Mapped[UUIDValue] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    auction_id: Mapped[UUIDValue] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("auction_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # Only battles played live have an owner and recorded choices.
    player_id: Mapped[UUIDValue | None] = mapped_column(UUID(as_uuid=True))
    inputs: Mapped[list | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="finished")
    format: Mapped[str] = mapped_column(String(64), nullable=False)
    seed: Mapped[int] = mapped_column(Integer, nullable=False)
    sides: Mapped[list] = mapped_column(JSONB, nullable=False)
    winner: Mapped[str | None] = mapped_column(String(64))
    turns: Mapped[int] = mapped_column(Integer, nullable=False)
    log: Mapped[list] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.clock_timestamp()
    )


class RandomBattle(Base):
    """Kept apart from draft battles: it has no auction, only an owner secret (hashed)."""

    __tablename__ = "random_battles"
    __table_args__ = (
        Index("ix_random_battles_owner", "owner_hash"),
        Index(
            "uq_random_battles_live",
            "owner_hash",
            unique=True,
            postgresql_where=text("status = 'live'"),
        ),
    )

    id: Mapped[UUIDValue] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    owner_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    seed: Mapped[int] = mapped_column(Integer, nullable=False)
    rerolls: Mapped[int] = mapped_column(Integer, nullable=False)
    sides: Mapped[list] = mapped_column(JSONB, nullable=False)
    inputs: Mapped[list] = mapped_column(JSONB, nullable=False)
    winner: Mapped[str | None] = mapped_column(String(64))
    turns: Mapped[int] = mapped_column(Integer, nullable=False)
    log: Mapped[list] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.clock_timestamp()
    )
