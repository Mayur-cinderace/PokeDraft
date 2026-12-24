from datetime import datetime
from uuid import UUID as UUIDValue

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    SmallInteger,
    String,
    UniqueConstraint,
    and_,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, foreign, mapped_column, relationship

from app.core.database import Base
from app.models.room import RoomPlayer
from app.models.valuation import PokemonValuation


class AuctionSession(Base):
    __tablename__ = "auction_sessions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["room_id"],
            ["rooms.id"],
            name="fk_auction_sessions_room",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["valuation_version_id", "dataset_version_id"],
            ["valuation_versions.id", "valuation_versions.dataset_version_id"],
            name="fk_auction_sessions_valuation_snapshot",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["room_id", "creator_player_id"],
            ["room_players.room_id", "room_players.id"],
            name="fk_auction_sessions_creator",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("room_id", name="uq_auction_sessions_room"),
        UniqueConstraint("id", "room_id", name="uq_auction_sessions_id_room"),
        UniqueConstraint(
            "id",
            "valuation_version_id",
            name="uq_auction_sessions_id_valuation_version",
        ),
        CheckConstraint(
            "status IN ('ready', 'running', 'awaiting_players', 'awaiting_ai', "
            "'completed', 'incomplete')",
            name="ck_auction_sessions_status",
        ),
        CheckConstraint(
            "auction_revision >= 0 AND last_action_sequence >= 0",
            name="ck_auction_sessions_revision_sequence",
        ),
        CheckConstraint(
            "("
            "(status = 'ready' AND started_at IS NULL AND completed_at IS NULL "
            "AND completion_reason IS NULL)"
            " OR (status IN ('running', 'awaiting_players', 'awaiting_ai') "
            "AND started_at IS NOT NULL AND completed_at IS NULL "
            "AND completion_reason IS NULL)"
            " OR (status = 'completed' AND started_at IS NOT NULL "
            "AND completed_at IS NOT NULL AND completion_reason = 'rosters_complete')"
            " OR (status = 'incomplete' AND completed_at IS NOT NULL "
            "AND completion_reason IN ('pool_exhausted', 'no_eligible_humans', 'room_closed'))"
            ")",
            name="ck_auction_sessions_timestamp_state",
        ),
        Index(
            "ix_auction_sessions_active_status",
            "status",
            postgresql_where=text(
                "status IN ('ready', 'running', 'awaiting_players', 'awaiting_ai')"
            ),
        ),
    )

    id: Mapped[UUIDValue] = mapped_column(UUID(as_uuid=True), primary_key=True)
    room_id: Mapped[UUIDValue] = mapped_column(UUID(as_uuid=True), nullable=False)
    valuation_version_id: Mapped[int] = mapped_column(Integer, nullable=False)
    dataset_version_id: Mapped[int] = mapped_column(Integer, nullable=False)
    creator_player_id: Mapped[UUIDValue] = mapped_column(UUID(as_uuid=True), nullable=False)
    execution_phase: Mapped[str] = mapped_column(
        String(8), nullable=False, server_default="human", default="human"
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="ready")
    auction_revision: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
        server_default="1",
    )
    last_action_sequence: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
        server_default="0",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.clock_timestamp(),
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completion_reason: Mapped[str | None] = mapped_column(String(32))

    room = relationship("Room", foreign_keys=[room_id], viewonly=True)


class AuctionParticipant(Base):
    __tablename__ = "auction_participants"
    __table_args__ = (
        ForeignKeyConstraint(
            ["auction_id", "room_id"],
            ["auction_sessions.id", "auction_sessions.room_id"],
            name="fk_auction_participants_session_room",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["room_id", "player_id"],
            ["room_players.room_id", "room_players.id"],
            name="fk_auction_participants_room_player",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "auction_id",
            "room_id",
            "player_id",
            name="uq_auction_participants_session_room_player",
        ),
        CheckConstraint(
            "kind_snapshot IN ('human', 'ai')",
            name="ck_auction_participants_kind",
        ),
        CheckConstraint(
            "starting_credits = 1000 AND spent_credits >= 0 AND spent_credits <= starting_credits",
            name="ck_auction_participants_budget",
        ),
        CheckConstraint(
            "roster_count >= 0 AND roster_count <= 10",
            name="ck_auction_participants_roster_count",
        ),
        CheckConstraint(
            "participation_status IN ('eligible', 'departed', 'complete')",
            name="ck_auction_participants_status",
        ),
        CheckConstraint(
            "(participation_status = 'complete') = (roster_count = 10)",
            name="ck_auction_participants_complete_status",
        ),
        Index(
            "ix_auction_participants_room_player",
            "room_id",
            "player_id",
        ),
        Index(
            "ix_auction_participants_status",
            "auction_id",
            "participation_status",
        ),
    )

    auction_id: Mapped[UUIDValue] = mapped_column(UUID(as_uuid=True), primary_key=True)
    room_id: Mapped[UUIDValue] = mapped_column(UUID(as_uuid=True), nullable=False)
    player_id: Mapped[UUIDValue] = mapped_column(UUID(as_uuid=True), primary_key=True)
    kind_snapshot: Mapped[str] = mapped_column(String(8), nullable=False)
    ai_strategy_snapshot: Mapped[str | None] = mapped_column(String(16), nullable=True)
    display_name_snapshot: Mapped[str] = mapped_column(String(20), nullable=False)
    starting_credits: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default="1000",
    )
    spent_credits: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default="0",
    )
    roster_count: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
        server_default="0",
    )
    participation_status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        server_default="eligible",
    )

    room_player = relationship(
        "RoomPlayer",
        primaryjoin=lambda: and_(
            foreign(AuctionParticipant.room_id) == RoomPlayer.room_id,
            foreign(AuctionParticipant.player_id) == RoomPlayer.id,
        ),
        viewonly=True,
    )
    auction = relationship(
        "AuctionSession",
        primaryjoin=lambda: and_(
            foreign(AuctionParticipant.auction_id) == AuctionSession.id,
            foreign(AuctionParticipant.room_id) == AuctionSession.room_id,
        ),
        viewonly=True,
    )


class AuctionPoolItem(Base):
    __tablename__ = "auction_pool_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["auction_id", "valuation_version_id"],
            ["auction_sessions.id", "auction_sessions.valuation_version_id"],
            name="fk_auction_pool_items_session_valuation",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["valuation_version_id", "pokemon_id"],
            ["pokemon_valuations.valuation_version_id", "pokemon_valuations.pokemon_id"],
            name="fk_auction_pool_items_valuation",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "auction_id",
            "initial_queue_order",
            name="uq_auction_pool_items_initial_order",
        ),
        CheckConstraint(
            "source_status IN ('valued', 'insufficient_data')",
            name="ck_auction_pool_items_source_status",
        ),
        CheckConstraint(
            "(source_status = 'valued' AND source_base_bid IS NOT NULL "
            "AND source_base_bid = opening_bid)"
            " OR (source_status = 'insufficient_data' AND source_base_bid IS NULL "
            "AND opening_bid = 10)",
            name="ck_auction_pool_items_opening_bid_source",
        ),
        CheckConstraint(
            "opening_bid >= 10 AND opening_bid <= 150 AND opening_bid % 5 = 0",
            name="ck_auction_pool_items_opening_bid",
        ),
        CheckConstraint(
            "initial_queue_order >= 1 AND attempt_count >= 0 AND attempt_count <= 3",
            name="ck_auction_pool_items_order_attempts",
        ),
        CheckConstraint(
            "pool_state IN ('available', 'in_progress', 'sold', 'exhausted')",
            name="ck_auction_pool_items_state",
        ),
        CheckConstraint(
            "(retry_round IS NULL AND retry_order IS NULL)"
            " OR (retry_round IN (1, 2) AND retry_order >= 1)",
            name="ck_auction_pool_items_retry_position",
        ),
        Index(
            "uq_auction_pool_items_retry_position",
            "auction_id",
            "retry_round",
            "retry_order",
            unique=True,
            postgresql_where=text("retry_round IS NOT NULL"),
        ),
        Index(
            "ix_auction_pool_items_state_queue",
            "auction_id",
            "pool_state",
            "initial_queue_order",
        ),
    )

    auction_id: Mapped[UUIDValue] = mapped_column(UUID(as_uuid=True), primary_key=True)
    valuation_version_id: Mapped[int] = mapped_column(Integer, nullable=False)
    pokemon_id: Mapped[str] = mapped_column(String(96), primary_key=True)
    source_status: Mapped[str] = mapped_column(String(32), nullable=False)
    source_base_bid: Mapped[int | None] = mapped_column(Integer)
    opening_bid: Mapped[int] = mapped_column(Integer, nullable=False)
    initial_queue_order: Mapped[int] = mapped_column(Integer, nullable=False)
    retry_round: Mapped[int | None] = mapped_column(SmallInteger)
    retry_order: Mapped[int | None] = mapped_column(Integer)
    attempt_count: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
        server_default="0",
    )
    pool_state: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        server_default="available",
    )

    valuation = relationship(
        "PokemonValuation",
        primaryjoin=lambda: and_(
            foreign(AuctionPoolItem.valuation_version_id) == PokemonValuation.valuation_version_id,
            foreign(AuctionPoolItem.pokemon_id) == PokemonValuation.pokemon_id,
        ),
        viewonly=True,
    )
    auction = relationship(
        "AuctionSession",
        primaryjoin=lambda: and_(
            foreign(AuctionPoolItem.auction_id) == AuctionSession.id,
            foreign(AuctionPoolItem.valuation_version_id) == AuctionSession.valuation_version_id,
        ),
        viewonly=True,
    )


class AuctionLot(Base):
    __tablename__ = "auction_lots"
    __table_args__ = (
        ForeignKeyConstraint(
            ["auction_id", "pokemon_id"],
            ["auction_pool_items.auction_id", "auction_pool_items.pokemon_id"],
            name="fk_auction_lots_pool_item",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["auction_id", "leader_player_id"],
            ["auction_participants.auction_id", "auction_participants.player_id"],
            name="fk_auction_lots_leader",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["auction_id", "winner_player_id"],
            ["auction_participants.auction_id", "auction_participants.player_id"],
            name="fk_auction_lots_winner",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("auction_id", "id", name="uq_auction_lots_session_id"),
        UniqueConstraint(
            "auction_id",
            "pokemon_id",
            "attempt_no",
            name="uq_auction_lots_pokemon_attempt",
        ),
        UniqueConstraint(
            "auction_id",
            "id",
            "pokemon_id",
            name="uq_auction_lots_session_id_pokemon",
        ),
        CheckConstraint(
            "attempt_no >= 1 AND attempt_no <= 3",
            name="ck_auction_lots_attempt",
        ),
        CheckConstraint(
            "opening_bid >= 10 AND opening_bid <= 150 AND opening_bid % 5 = 0",
            name="ck_auction_lots_opening_bid",
        ),
        CheckConstraint(
            "current_high_bid IS NULL OR (current_high_bid >= opening_bid "
            "AND current_high_bid <= 1000 AND current_high_bid % 5 = 0)",
            name="ck_auction_lots_current_bid",
        ),
        CheckConstraint(
            "(current_high_bid IS NULL) = (leader_player_id IS NULL)",
            name="ck_auction_lots_leader_bid_pair",
        ),
        CheckConstraint(
            "state IN ('open', 'awarded', 'unsold', 'voided')",
            name="ck_auction_lots_state",
        ),
        CheckConstraint(
            "("
            "(state = 'open' AND closed_at IS NULL "
            "AND ((deadline_at IS NOT NULL AND paused_remaining_ms IS NULL) "
            "OR (deadline_at IS NULL AND paused_remaining_ms >= 0)))"
            " OR (state <> 'open' AND closed_at IS NOT NULL "
            "AND deadline_at IS NULL AND paused_remaining_ms IS NULL)"
            ")",
            name="ck_auction_lots_timestamp_state",
        ),
        CheckConstraint(
            "(state = 'awarded' AND winner_player_id IS NOT NULL)"
            " OR (state <> 'awarded' AND winner_player_id IS NULL)",
            name="ck_auction_lots_winner_state",
        ),
        Index(
            "uq_auction_lots_one_open_per_auction",
            "auction_id",
            unique=True,
            postgresql_where=text("state = 'open'"),
        ),
        Index(
            "ix_auction_lots_open_deadline",
            "deadline_at",
            postgresql_where=text("state = 'open' AND deadline_at IS NOT NULL"),
        ),
    )

    id: Mapped[UUIDValue] = mapped_column(UUID(as_uuid=True), primary_key=True)
    auction_id: Mapped[UUIDValue] = mapped_column(UUID(as_uuid=True), nullable=False)
    pokemon_id: Mapped[str] = mapped_column(String(96), nullable=False)
    attempt_no: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False)
    opening_bid: Mapped[int] = mapped_column(Integer, nullable=False)
    current_high_bid: Mapped[int | None] = mapped_column(Integer)
    leader_player_id: Mapped[UUIDValue | None] = mapped_column(UUID(as_uuid=True))
    winner_player_id: Mapped[UUIDValue | None] = mapped_column(UUID(as_uuid=True))
    opened_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.clock_timestamp(),
    )
    deadline_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    paused_remaining_ms: Mapped[int | None] = mapped_column(BigInteger)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    pool_item = relationship(
        "AuctionPoolItem",
        primaryjoin=lambda: and_(
            foreign(AuctionLot.auction_id) == AuctionPoolItem.auction_id,
            foreign(AuctionLot.pokemon_id) == AuctionPoolItem.pokemon_id,
        ),
        viewonly=True,
    )
    leader = relationship(
        "AuctionParticipant",
        primaryjoin=lambda: and_(
            foreign(AuctionLot.auction_id) == AuctionParticipant.auction_id,
            foreign(AuctionLot.leader_player_id) == AuctionParticipant.player_id,
        ),
        viewonly=True,
    )
    winner = relationship(
        "AuctionParticipant",
        primaryjoin=lambda: and_(
            foreign(AuctionLot.auction_id) == AuctionParticipant.auction_id,
            foreign(AuctionLot.winner_player_id) == AuctionParticipant.player_id,
        ),
        viewonly=True,
    )


class AuctionAction(Base):
    __tablename__ = "auction_actions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["auction_id"],
            ["auction_sessions.id"],
            name="fk_auction_actions_session",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["auction_id", "actor_player_id"],
            ["auction_participants.auction_id", "auction_participants.player_id"],
            name="fk_auction_actions_actor",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["auction_id", "lot_id"],
            ["auction_lots.auction_id", "auction_lots.id"],
            name="fk_auction_actions_lot",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "auction_id",
            "event_id",
            name="uq_auction_actions_session_event",
        ),
        UniqueConstraint(
            "auction_id",
            "action_sequence",
            name="uq_auction_actions_sequence",
        ),
        CheckConstraint(
            "action_sequence >= 1 AND auction_revision >= 1",
            name="ck_auction_actions_sequence_revision",
        ),
        CheckConstraint(
            "action_type IN ('created', 'started', 'lot_opened', 'bid_accepted', "
            "'pass_recorded', 'lot_awarded', 'lot_unsold', 'lot_voided', "
            "'participant_changed', 'status_changed')",
            name="ck_auction_actions_type",
        ),
    )

    event_id: Mapped[UUIDValue] = mapped_column(UUID(as_uuid=True), primary_key=True)
    auction_id: Mapped[UUIDValue] = mapped_column(UUID(as_uuid=True), nullable=False)
    action_sequence: Mapped[int] = mapped_column(BigInteger, nullable=False)
    auction_revision: Mapped[int] = mapped_column(BigInteger, nullable=False)
    action_type: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_player_id: Mapped[UUIDValue | None] = mapped_column(UUID(as_uuid=True))
    lot_id: Mapped[UUIDValue | None] = mapped_column(UUID(as_uuid=True))
    amount: Mapped[int | None] = mapped_column(Integer)
    details: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        server_default=text("'{}'::jsonb"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.clock_timestamp(),
    )

    auction = relationship("AuctionSession", foreign_keys=[auction_id], viewonly=True)
    actor = relationship(
        "AuctionParticipant",
        primaryjoin=lambda: and_(
            foreign(AuctionAction.auction_id) == AuctionParticipant.auction_id,
            foreign(AuctionAction.actor_player_id) == AuctionParticipant.player_id,
        ),
        viewonly=True,
    )
    lot = relationship(
        "AuctionLot",
        primaryjoin=lambda: and_(
            foreign(AuctionAction.auction_id) == AuctionLot.auction_id,
            foreign(AuctionAction.lot_id) == AuctionLot.id,
        ),
        viewonly=True,
    )


class AuctionBid(Base):
    __tablename__ = "auction_bids"
    __table_args__ = (
        ForeignKeyConstraint(
            ["auction_id", "lot_id"],
            ["auction_lots.auction_id", "auction_lots.id"],
            name="fk_auction_bids_lot",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["auction_id", "player_id"],
            ["auction_participants.auction_id", "auction_participants.player_id"],
            name="fk_auction_bids_participant",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["auction_id", "action_id"],
            ["auction_actions.auction_id", "auction_actions.event_id"],
            name="fk_auction_bids_action",
            ondelete="RESTRICT",
            deferrable=True,
            initially="DEFERRED",
        ),
        UniqueConstraint("lot_id", "bid_sequence", name="uq_auction_bids_lot_sequence"),
        UniqueConstraint("auction_id", "action_id", name="uq_auction_bids_action"),
        CheckConstraint(
            "amount > 0 AND amount % 5 = 0",
            name="ck_auction_bids_amount",
        ),
        CheckConstraint(
            "bid_sequence >= 1",
            name="ck_auction_bids_sequence",
        ),
    )

    id: Mapped[UUIDValue] = mapped_column(UUID(as_uuid=True), primary_key=True)
    auction_id: Mapped[UUIDValue] = mapped_column(UUID(as_uuid=True), nullable=False)
    lot_id: Mapped[UUIDValue] = mapped_column(UUID(as_uuid=True), nullable=False)
    player_id: Mapped[UUIDValue] = mapped_column(UUID(as_uuid=True), nullable=False)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    bid_sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    action_id: Mapped[UUIDValue] = mapped_column(UUID(as_uuid=True), nullable=False)
    accepted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.clock_timestamp(),
    )

    lot = relationship(
        "AuctionLot",
        primaryjoin=lambda: and_(
            foreign(AuctionBid.auction_id) == AuctionLot.auction_id,
            foreign(AuctionBid.lot_id) == AuctionLot.id,
        ),
        viewonly=True,
    )
    participant = relationship(
        "AuctionParticipant",
        primaryjoin=lambda: and_(
            foreign(AuctionBid.auction_id) == AuctionParticipant.auction_id,
            foreign(AuctionBid.player_id) == AuctionParticipant.player_id,
        ),
        viewonly=True,
    )


class AuctionRoster(Base):
    __tablename__ = "auction_roster"
    __table_args__ = (
        ForeignKeyConstraint(
            ["auction_id", "room_id", "player_id"],
            [
                "auction_participants.auction_id",
                "auction_participants.room_id",
                "auction_participants.player_id",
            ],
            name="fk_auction_roster_participant",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["auction_id", "pokemon_id"],
            ["auction_pool_items.auction_id", "auction_pool_items.pokemon_id"],
            name="fk_auction_roster_pool_item",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["auction_id", "lot_id", "pokemon_id"],
            ["auction_lots.auction_id", "auction_lots.id", "auction_lots.pokemon_id"],
            name="fk_auction_roster_lot",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "auction_id",
            "lot_id",
            name="uq_auction_roster_lot",
        ),
        CheckConstraint(
            "amount > 0 AND amount <= 1000 AND amount % 5 = 0",
            name="ck_auction_roster_amount",
        ),
        Index("ix_auction_roster_participant", "auction_id", "player_id"),
    )

    auction_id: Mapped[UUIDValue] = mapped_column(UUID(as_uuid=True), primary_key=True)
    pokemon_id: Mapped[str] = mapped_column(String(96), primary_key=True)
    room_id: Mapped[UUIDValue] = mapped_column(UUID(as_uuid=True), nullable=False)
    player_id: Mapped[UUIDValue] = mapped_column(UUID(as_uuid=True), nullable=False)
    lot_id: Mapped[UUIDValue] = mapped_column(UUID(as_uuid=True), nullable=False)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    awarded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.clock_timestamp(),
    )

    lot = relationship(
        "AuctionLot",
        primaryjoin=lambda: and_(
            foreign(AuctionRoster.auction_id) == AuctionLot.auction_id,
            foreign(AuctionRoster.lot_id) == AuctionLot.id,
            foreign(AuctionRoster.pokemon_id) == AuctionLot.pokemon_id,
        ),
        viewonly=True,
    )
    participant = relationship(
        "AuctionParticipant",
        primaryjoin=lambda: and_(
            foreign(AuctionRoster.auction_id) == AuctionParticipant.auction_id,
            foreign(AuctionRoster.room_id) == AuctionParticipant.room_id,
            foreign(AuctionRoster.player_id) == AuctionParticipant.player_id,
        ),
        viewonly=True,
    )


class AuctionCreditLedger(Base):
    __tablename__ = "auction_credit_ledger"
    __table_args__ = (
        ForeignKeyConstraint(
            ["auction_id", "player_id"],
            ["auction_participants.auction_id", "auction_participants.player_id"],
            name="fk_auction_credit_ledger_participant",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["auction_id", "lot_id"],
            ["auction_lots.auction_id", "auction_lots.id"],
            name="fk_auction_credit_ledger_lot",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "(entry_type = 'grant' AND amount = 1000 AND lot_id IS NULL)"
            " OR (entry_type = 'purchase' AND amount < 0 AND amount % 5 = 0 "
            "AND lot_id IS NOT NULL)",
            name="ck_auction_credit_ledger_entry",
        ),
        Index(
            "uq_auction_credit_ledger_grant",
            "auction_id",
            "player_id",
            unique=True,
            postgresql_where=text("entry_type = 'grant'"),
        ),
        Index(
            "uq_auction_credit_ledger_purchase_lot",
            "auction_id",
            "lot_id",
            unique=True,
            postgresql_where=text("entry_type = 'purchase'"),
        ),
        Index(
            "ix_auction_credit_ledger_participant_history",
            "auction_id",
            "player_id",
            "created_at",
        ),
    )

    id: Mapped[UUIDValue] = mapped_column(UUID(as_uuid=True), primary_key=True)
    auction_id: Mapped[UUIDValue] = mapped_column(UUID(as_uuid=True), nullable=False)
    player_id: Mapped[UUIDValue] = mapped_column(UUID(as_uuid=True), nullable=False)
    lot_id: Mapped[UUIDValue | None] = mapped_column(UUID(as_uuid=True))
    entry_type: Mapped[str] = mapped_column(String(16), nullable=False)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.clock_timestamp(),
    )

    participant = relationship(
        "AuctionParticipant",
        primaryjoin=lambda: and_(
            foreign(AuctionCreditLedger.auction_id) == AuctionParticipant.auction_id,
            foreign(AuctionCreditLedger.player_id) == AuctionParticipant.player_id,
        ),
        viewonly=True,
    )


class AuctionRequest(Base):
    __tablename__ = "auction_requests"
    __table_args__ = (
        ForeignKeyConstraint(
            ["room_id", "player_id"],
            ["room_players.room_id", "room_players.id"],
            name="fk_auction_requests_room_player",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["auction_id", "room_id"],
            ["auction_sessions.id", "auction_sessions.room_id"],
            name="fk_auction_requests_session_room",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "room_id",
            "player_id",
            "operation",
            "idempotency_key",
            name="uq_auction_requests_idempotency_scope",
        ),
        CheckConstraint(
            "char_length(operation) BETWEEN 1 AND 32",
            name="ck_auction_requests_operation",
        ),
        CheckConstraint(
            "octet_length(request_hash) = 32",
            name="ck_auction_requests_hash",
        ),
        CheckConstraint(
            "("
            "response_status IS NULL AND response_body IS NULL AND completed_at IS NULL"
            " OR (response_status IS NOT NULL AND response_status BETWEEN 100 AND 599 "
            "AND response_body IS NOT NULL AND completed_at IS NOT NULL"
            ")"
            ")",
            name="ck_auction_requests_response_state",
        ),
        Index("ix_auction_requests_auction", "auction_id"),
    )

    id: Mapped[UUIDValue] = mapped_column(UUID(as_uuid=True), primary_key=True)
    room_id: Mapped[UUIDValue] = mapped_column(UUID(as_uuid=True), nullable=False)
    player_id: Mapped[UUIDValue] = mapped_column(UUID(as_uuid=True), nullable=False)
    operation: Mapped[str] = mapped_column(String(32), nullable=False)
    idempotency_key: Mapped[UUIDValue] = mapped_column(UUID(as_uuid=True), nullable=False)
    request_hash: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    auction_id: Mapped[UUIDValue | None] = mapped_column(UUID(as_uuid=True))
    response_status: Mapped[int | None] = mapped_column(SmallInteger)
    response_body: Mapped[dict | None] = mapped_column(JSONB)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    room_player = relationship(
        "RoomPlayer",
        primaryjoin=lambda: and_(
            foreign(AuctionRequest.room_id) == RoomPlayer.room_id,
            foreign(AuctionRequest.player_id) == RoomPlayer.id,
        ),
        viewonly=True,
    )


class AiDecision(Base):
    """Operational audit of AI decisions; bids and spending live in the auction tables."""

    __tablename__ = "ai_decisions"
    __table_args__ = (
        ForeignKeyConstraint(["auction_id"], ["auction_sessions.id"], ondelete="CASCADE"),
        UniqueConstraint(
            "auction_id",
            "participant_id",
            "lot_id",
            "input_auction_revision",
            name="uq_ai_decisions_input",
        ),
    )

    id: Mapped[UUIDValue] = mapped_column(UUID(as_uuid=True), primary_key=True)
    auction_id: Mapped[UUIDValue] = mapped_column(UUID(as_uuid=True), nullable=False)
    participant_id: Mapped[UUIDValue] = mapped_column(UUID(as_uuid=True), nullable=False)
    lot_id: Mapped[UUIDValue] = mapped_column(UUID(as_uuid=True), nullable=False)
    pokemon_id: Mapped[str] = mapped_column(String(96), nullable=False)
    input_auction_revision: Mapped[int] = mapped_column(BigInteger, nullable=False)
    strategy_id: Mapped[str] = mapped_column(String(16), nullable=False)
    strategy_version: Mapped[str] = mapped_column(String(16), nullable=False)
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    amount: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reason: Mapped[str] = mapped_column(String(64), nullable=False)
    summary: Mapped[dict] = mapped_column(JSONB, nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False)
    result_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    action_event_id: Mapped[UUIDValue | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.clock_timestamp()
    )
