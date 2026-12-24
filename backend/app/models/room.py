from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    LargeBinary,
    SmallInteger,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Room(Base):
    __tablename__ = "rooms"
    __table_args__ = (
        ForeignKeyConstraint(
            ["id", "host_player_id"],
            ["room_players.room_id", "room_players.id"],
            name="fk_rooms_host_same_room",
            ondelete="SET NULL",
            deferrable=True,
            initially="deferred",
        ),
        CheckConstraint(
            "code ~ '^[ABCDEFGHJKLMNPQRSTUVWXYZ23456789]{6}$'",
            name="ck_rooms_code_alphabet",
        ),
        CheckConstraint(
            "status IN ('lobby', 'initialized', 'closed')",
            name="ck_rooms_status",
        ),
        CheckConstraint("room_revision >= 0", name="ck_rooms_revision"),
        CheckConstraint(
            "active_player_count >= 0 AND active_player_count <= 8",
            name="ck_rooms_active_player_count",
        ),
        CheckConstraint(
            "("
            "(status = 'lobby' AND initialized_at IS NULL AND closed_at IS NULL)"
            " OR (status = 'initialized' AND initialized_at IS NOT NULL "
            "AND closed_at IS NULL)"
            " OR (status = 'closed' AND closed_at IS NOT NULL)"
            ")",
            name="ck_rooms_timestamp_state",
        ),
        UniqueConstraint("code", name="uq_rooms_code"),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=True), primary_key=True)
    code: Mapped[str] = mapped_column(String(6), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    host_player_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
    )
    room_revision: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
        default=0,
        server_default="0",
    )
    active_player_count: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
        default=0,
        server_default="0",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.clock_timestamp(),
    )
    initialized_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    closed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )


class RoomPlayer(Base):
    __tablename__ = "room_players"
    __table_args__ = (
        ForeignKeyConstraint(
            ["room_id"],
            ["rooms.id"],
            name="fk_room_players_room",
            ondelete="CASCADE",
        ),
        UniqueConstraint("room_id", "id", name="uq_room_players_room_id_id"),
        UniqueConstraint(
            "room_id",
            "join_order",
            name="uq_room_players_room_join_order",
        ),
        CheckConstraint("kind IN ('human', 'ai')", name="ck_room_players_kind"),
        CheckConstraint(
            "ai_strategy IS NULL OR (kind = 'ai' AND ai_strategy IN "
            "('conservative', 'aggressive', 'balanced', 'adaptive'))",
            name="ck_room_players_ai_strategy",
        ),
        CheckConstraint(
            "char_length(btrim(display_name)) >= 1 AND char_length(display_name) <= 20",
            name="ck_room_players_display_name",
        ),
        CheckConstraint("slot >= 1 AND slot <= 8", name="ck_room_players_slot"),
        CheckConstraint(
            "presence IN ('connected', 'reconnecting', 'left')",
            name="ck_room_players_presence",
        ),
        CheckConstraint(
            "("
            "(kind = 'ai' AND reconnect_token_hash IS NULL)"
            " OR (kind = 'human' AND presence = 'left' "
            "AND reconnect_token_hash IS NULL)"
            " OR (kind = 'human' AND presence IN ('connected', 'reconnecting') "
            "AND reconnect_token_hash IS NOT NULL)"
            ")",
            name="ck_room_players_reconnect_hash",
        ),
        CheckConstraint(
            "NOT (kind = 'ai' AND is_host)",
            name="ck_room_players_ai_not_host",
        ),
        CheckConstraint(
            "(presence = 'reconnecting' AND reconnect_grace_expires_at IS NOT NULL)"
            " OR (presence <> 'reconnecting' AND reconnect_grace_expires_at IS NULL)",
            name="ck_room_players_reconnect_grace",
        ),
        CheckConstraint(
            "(presence = 'left' AND left_at IS NOT NULL AND NOT is_host)"
            " OR (presence <> 'left' AND left_at IS NULL)",
            name="ck_room_players_left_state",
        ),
        Index(
            "uq_room_players_active_slot",
            "room_id",
            "slot",
            unique=True,
            postgresql_where="presence <> 'left'",
        ),
        Index(
            "uq_room_players_one_host",
            "room_id",
            unique=True,
            postgresql_where="is_host = true",
        ),
        Index("ix_room_players_room_presence", "room_id", "presence"),
        Index(
            "ix_room_players_reconnect_expiry",
            "presence",
            "reconnect_grace_expires_at",
        ),
        Index(
            "ix_room_players_room_kind_presence",
            "room_id",
            "kind",
            "presence",
        ),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=True), primary_key=True)
    room_id: Mapped[str] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("rooms.id", ondelete="CASCADE"),
        nullable=False,
    )
    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    ai_strategy: Mapped[str | None] = mapped_column(String(16), nullable=True)
    display_name: Mapped[str] = mapped_column(String(20), nullable=False)
    slot: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    join_order: Mapped[int] = mapped_column(BigInteger, nullable=False)
    presence: Mapped[str] = mapped_column(String(16), nullable=False)
    is_host: Mapped[bool] = mapped_column(Boolean, nullable=False)
    reconnect_token_hash: Mapped[bytes | None] = mapped_column(
        LargeBinary,
        nullable=True,
    )
    reconnect_grace_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    last_seen_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    roster_locked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    left_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.clock_timestamp(),
    )


class RoomWsTicket(Base):
    __tablename__ = "room_ws_tickets"
    __table_args__ = (
        ForeignKeyConstraint(
            ["room_id", "player_id"],
            ["room_players.room_id", "room_players.id"],
            name="fk_room_ws_tickets_room_player",
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "used_at IS NULL OR used_at >= created_at",
            name="ck_room_ws_tickets_used_after_create",
        ),
        UniqueConstraint("ticket_hash", name="uq_room_ws_tickets_hash"),
        UniqueConstraint(
            "room_id",
            "player_id",
            "connection_session_id",
            name="uq_room_ws_tickets_room_player_session",
        ),
        Index("ix_room_ws_tickets_expiry", "expires_at"),
        Index("ix_room_ws_tickets_room_player", "room_id", "player_id"),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=True), primary_key=True)
    room_id: Mapped[str] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("rooms.id", ondelete="CASCADE"),
        nullable=False,
    )
    player_id: Mapped[str] = mapped_column(UUID(as_uuid=True), nullable=False)
    connection_session_id: Mapped[str] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
    )
    ticket_hash: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.clock_timestamp(),
    )


class RoomPresenceSession(Base):
    __tablename__ = "room_presence_sessions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["room_id", "player_id"],
            ["room_players.room_id", "room_players.id"],
            name="fk_room_presence_sessions_room_player",
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "("
            "(disconnected_at IS NULL AND lease_expires_at IS NOT NULL)"
            " OR (disconnected_at IS NOT NULL AND lease_expires_at IS NULL)"
            ")",
            name="ck_room_presence_session_state",
        ),
        UniqueConstraint(
            "room_id",
            "player_id",
            "connection_session_id",
            name="uq_room_presence_room_player_session",
        ),
        Index(
            "ix_room_presence_room_player",
            "room_id",
            "player_id",
            "disconnected_at",
        ),
        Index("ix_room_presence_lease_expiry", "lease_expires_at"),
    )

    id: Mapped[str] = mapped_column(UUID(as_uuid=True), primary_key=True)
    room_id: Mapped[str] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("rooms.id", ondelete="CASCADE"),
        nullable=False,
    )
    player_id: Mapped[str] = mapped_column(UUID(as_uuid=True), nullable=False)
    connection_session_id: Mapped[str] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
    )
    connected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.clock_timestamp(),
    )
    disconnected_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
