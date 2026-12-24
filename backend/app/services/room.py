import hashlib
import hmac
import json
import secrets
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import exists, func, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.room import Room, RoomPlayer, RoomPresenceSession, RoomWsTicket
from app.schemas.room import (
    RoomPlayerOut,
    RoomSnapshotOut,
    WsTicketResponse,
)

ROOM_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
ROOM_CODE_LENGTH = 6
MAX_PLAYERS = 8
MIN_CONNECTED_HUMANS_TO_INITIALIZE = 1
MAX_DISPLAY_NAME_LENGTH = 20
DEFAULT_RECONNECT_GRACE_SECONDS = 60
DEFAULT_WS_TICKET_TTL_SECONDS = 30

RoomStatus = Literal["lobby", "initialized", "closed"]
PlayerKind = Literal["human", "ai"]
PlayerPresence = Literal["connected", "reconnecting", "left"]


class RoomDomainError(ValueError):
    """Raised when a pure room-domain precondition fails."""


class RoomServiceError(Exception):
    """Raised when a transactional room mutation cannot be completed."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class RoomMutationResult:
    room: RoomSnapshotOut
    player: RoomPlayerOut | None = None
    reconnect_token: str | None = None


@dataclass(frozen=True)
class ConsumedWebSocketTicket:
    id: UUID
    room_id: UUID
    player_id: UUID
    connection_session_id: UUID
    expires_at: datetime
    used_at: datetime
    created_at: datetime


@dataclass(frozen=True)
class RoomPlayerState:
    player_id: UUID
    kind: PlayerKind
    display_name: str
    slot: int
    join_order: int
    presence: PlayerPresence
    is_host: bool = False


@dataclass(frozen=True)
class RoomState:
    room_id: UUID
    code: str
    status: RoomStatus
    host_player_id: UUID | None
    room_revision: int
    players: tuple[RoomPlayerState, ...]


def generate_room_code() -> str:
    return "".join(secrets.choice(ROOM_CODE_ALPHABET) for _ in range(ROOM_CODE_LENGTH))


def normalize_room_code(value: str) -> str:
    normalized = value.strip().upper()
    if len(normalized) != ROOM_CODE_LENGTH:
        raise RoomDomainError("room code must contain exactly 6 characters")
    if any(character not in ROOM_CODE_ALPHABET for character in normalized):
        raise RoomDomainError("room code contains an invalid character")
    return normalized


def generate_reconnect_token() -> str:
    return secrets.token_urlsafe(32)


def generate_websocket_ticket() -> str:
    return secrets.token_urlsafe(32)


def hash_secret(value: str) -> bytes:
    if not value:
        raise RoomDomainError("secret cannot be empty")
    return hashlib.sha256(value.encode("utf-8")).digest()


def verify_secret_hash(value: str, expected: bytes) -> bool:
    if not value or len(expected) != hashlib.sha256().digest_size:
        return False
    return hmac.compare_digest(hash_secret(value), expected)


def normalize_display_name(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = value.strip()
    return normalized or None


def fallback_display_name(player_id: UUID | None = None) -> str:
    identifier = (player_id or uuid4()).hex[:8]
    return f"Player-{identifier}"


def get_display_name(value: str | None, player_id: UUID | None = None) -> str:
    normalized = normalize_display_name(value)
    if normalized is None:
        return fallback_display_name(player_id)
    if len(normalized) > MAX_DISPLAY_NAME_LENGTH:
        return fallback_display_name(player_id)
    return normalized


def _new_ai_player(
    room_id: UUID,
    slot: int,
    join_order: int,
    now: datetime,
    display_name: str | None = None,
    strategy_id: str = "balanced",
) -> RoomPlayer:
    player_id = uuid4()
    return RoomPlayer(
        id=player_id,
        room_id=room_id,
        kind="ai",
        ai_strategy=strategy_id,
        display_name=get_display_name(display_name, player_id),
        slot=slot,
        join_order=join_order,
        presence="connected",
        is_host=False,
        reconnect_token_hash=None,
        reconnect_grace_expires_at=None,
        last_seen_at=now,
        roster_locked_at=None,
        left_at=None,
        created_at=now,
    )


def allocate_lowest_slot(active_slots: Iterable[int]) -> int:
    occupied = set(active_slots)
    for slot in range(1, MAX_PLAYERS + 1):
        if slot not in occupied:
            return slot
    raise RoomDomainError("room is full")


def allocate_join_order(players: Iterable[RoomPlayerState]) -> int:
    orders = [player.join_order for player in players]
    return max(orders, default=0) + 1


def active_roster(players: Iterable[RoomPlayerState]) -> tuple[RoomPlayerState, ...]:
    return tuple(
        player
        for player in players
        if player.presence != "left"
    )


def active_humans(players: Iterable[RoomPlayerState]) -> tuple[RoomPlayerState, ...]:
    return tuple(
        player
        for player in players
        if player.kind == "human" and player.presence in ("connected", "reconnecting")
    )


def connected_humans(players: Iterable[RoomPlayerState]) -> tuple[RoomPlayerState, ...]:
    return tuple(
        player
        for player in players
        if player.kind == "human" and player.presence == "connected"
    )


def can_initialize(room_status: RoomStatus, players: Iterable[RoomPlayerState]) -> bool:
    roster = tuple(players)
    if room_status != "lobby":
        return False
    active = active_roster(roster)
    if len(active) < 1 or len(active) > MAX_PLAYERS:
        return False
    return len(connected_humans(roster)) >= MIN_CONNECTED_HUMANS_TO_INITIALIZE


def validate_room_state_transition(
    from_status: RoomStatus,
    action: str,
    to_status: RoomStatus,
) -> bool:
    transitions: dict[tuple[RoomStatus, str], RoomStatus] = {
        ("lobby", "initialize"): "initialized",
        ("lobby", "close_last_human_leave"): "closed",
        ("lobby", "close_last_human_expiry"): "closed",
        ("initialized", "human_departure"): "initialized",
        ("initialized", "auction_owned_close"): "closed",
    }
    return transitions.get((from_status, action)) == to_status


def validate_lobby_only_operation(room_status: RoomStatus, operation: str) -> None:
    del operation
    if room_status != "lobby":
        raise RoomDomainError("operation is allowed only while room is in lobby")


def validate_join(room_status: RoomStatus, active_player_count: int) -> None:
    if room_status != "lobby":
        raise RoomDomainError("room is not in lobby")
    if active_player_count < 0 or active_player_count >= MAX_PLAYERS:
        if active_player_count >= MAX_PLAYERS:
            raise RoomDomainError("room is full")
        raise RoomDomainError("invalid player count")


def validate_initialized_roster_mutation(room_status: RoomStatus) -> None:
    if room_status == "initialized":
        raise RoomDomainError("initialized roster is locked")
    if room_status == "closed":
        raise RoomDomainError("closed rooms cannot mutate the roster")


def validate_ai_addition(
    room_status: RoomStatus,
    active_player_count: int,
    host_player_id: UUID,
    acting_player_id: UUID,
) -> None:
    if room_status != "lobby":
        raise RoomDomainError("AI can only be added in lobby")
    if active_player_count >= MAX_PLAYERS:
        raise RoomDomainError("room is full")
    if host_player_id != acting_player_id:
        raise RoomDomainError("host permission required")


def validate_ai_removal(
    room_status: RoomStatus,
    player: RoomPlayerState,
    host_player_id: UUID,
    acting_player_id: UUID,
) -> None:
    if room_status != "lobby":
        raise RoomDomainError("AI can only be removed in lobby")
    if player.kind != "ai":
        raise RoomDomainError("only AI players can be removed by this operation")
    if host_player_id != acting_player_id:
        raise RoomDomainError("host permission required")


def elect_host(
    players: Sequence[RoomPlayerState],
) -> RoomPlayerState | None:
    eligible = [
        player
        for player in players
        if player.kind == "human" and player.presence == "connected"
    ]
    if not eligible:
        return None
    return min(eligible, key=lambda player: player.join_order)


def can_restore_host(
    player: RoomPlayerState,
    grace_expires_at: datetime,
    now: datetime,
    room_host_player_id: UUID | None,
) -> bool:
    if player.kind != "human":
        return False
    if player.presence != "reconnecting":
        return False
    if room_host_player_id != player.player_id:
        return False
    return is_within_grace(grace_expires_at, now)


def is_within_grace(grace_expires_at: datetime, now: datetime) -> bool:
    grace = _as_utc(grace_expires_at)
    current = _as_utc(now)
    return grace > current


def grace_expired(grace_expires_at: datetime, now: datetime) -> bool:
    return not is_within_grace(grace_expires_at, now)


def grace_deadline(
    now: datetime,
    grace_seconds: int = DEFAULT_RECONNECT_GRACE_SECONDS,
) -> datetime:
    if grace_seconds < 1:
        raise RoomDomainError("reconnect grace must be positive")
    return _as_utc(now) + timedelta(seconds=grace_seconds)


def ticket_expiry(
    now: datetime,
    ttl_seconds: int = DEFAULT_WS_TICKET_TTL_SECONDS,
) -> datetime:
    if ttl_seconds < 1:
        raise RoomDomainError("ticket lifetime must be positive")
    return _as_utc(now) + timedelta(seconds=ttl_seconds)


def validate_reconnect_deadline(
    grace_expires_at: datetime,
    now: datetime,
) -> bool:
    if grace_expired(grace_expires_at, now):
        raise RoomDomainError("reconnect grace expired")
    return True


def validate_websocket_ticket(
    expires_at: datetime,
    used_at: datetime | None,
    expected_room_id: UUID,
    ticket_room_id: UUID,
    expected_player_id: UUID,
    ticket_player_id: UUID,
    expected_connection_session_id: UUID,
    ticket_connection_session_id: UUID,
    now: datetime,
) -> None:
    if expected_room_id != ticket_room_id:
        raise RoomDomainError("ticket room mismatch")
    if expected_player_id != ticket_player_id:
        raise RoomDomainError("ticket player mismatch")
    if expected_connection_session_id != ticket_connection_session_id:
        raise RoomDomainError("ticket session mismatch")
    if used_at is not None:
        raise RoomDomainError("ticket already consumed")
    if grace_expired(expires_at, now):
        raise RoomDomainError("ticket expired")


def validate_human_credentials(
    kind: PlayerKind,
    presence: PlayerPresence,
    reconnect_token_hash: bytes | None,
) -> None:
    if kind == "ai":
        if reconnect_token_hash is not None:
            raise RoomDomainError("AI player cannot have a reconnect credential")
        return
    if presence in ("connected", "reconnecting"):
        if reconnect_token_hash is None:
            raise RoomDomainError("active human requires a reconnect credential")
    elif presence == "left":
        if reconnect_token_hash is not None:
            raise RoomDomainError("left human must have an invalidated credential")


def validate_host_state(
    host_player_id: UUID | None,
    players: Iterable[RoomPlayerState],
) -> bool:
    roster = tuple(players)
    hosts = [player for player in roster if player.is_host]
    if host_player_id is None:
        return len(hosts) == 0
    if len(hosts) != 1:
        return False
    host = hosts[0]
    return (
        host.player_id == host_player_id
        and host.kind == "human"
        and host.presence in ("connected", "reconnecting")
    )


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class RoomService:
    """PostgreSQL-authoritative room mutation and snapshot service."""

    def __init__(
        self,
        db: AsyncSession,
        *,
        reconnect_grace_seconds: int | None = None,
        ws_ticket_lifetime_seconds: int | None = None,
        presence_lease_seconds: int | None = None,
    ) -> None:
        values = (
            (
                settings.room_reconnect_grace_seconds
                if reconnect_grace_seconds is None
                else reconnect_grace_seconds
            ),
            (
                settings.room_ws_ticket_lifetime_seconds
                if ws_ticket_lifetime_seconds is None
                else ws_ticket_lifetime_seconds
            ),
            (
                settings.room_presence_lease_seconds
                if presence_lease_seconds is None
                else presence_lease_seconds
            ),
        )
        if any(value < 1 for value in values):
            raise ValueError("Room timing settings must be positive.")
        self.db = db
        (
            self.reconnect_grace_seconds,
            self.ws_ticket_lifetime_seconds,
            self.presence_lease_seconds,
        ) = values

    async def create_room(self, display_name: str | None = None) -> RoomMutationResult:
        reconnect_token = generate_reconnect_token()
        reconnect_hash = hash_secret(reconnect_token)

        for _ in range(10):
            code = generate_room_code()
            try:
                async with self.db.begin():
                    now = await self._database_clock_timestamp()
                    room_id = uuid4()
                    room = Room(
                        id=room_id,
                        code=code,
                        status="lobby",
                        host_player_id=None,
                        room_revision=0,
                        active_player_count=0,
                        created_at=now,
                        initialized_at=None,
                        closed_at=None,
                    )
                    self.db.add(room)
                    await self.db.flush()

                    player_id = uuid4()
                    creator = RoomPlayer(
                        id=player_id,
                        room_id=room_id,
                        kind="human",
                        display_name=get_display_name(display_name, player_id),
                        slot=1,
                        join_order=1,
                        presence="reconnecting",
                        is_host=True,
                        reconnect_token_hash=reconnect_hash,
                        reconnect_grace_expires_at=grace_deadline(
                            now,
                            self.reconnect_grace_seconds,
                        ),
                        last_seen_at=now,
                        roster_locked_at=None,
                        left_at=None,
                        created_at=now,
                    )
                    self.db.add(creator)
                    await self.db.flush()

                    for slot in range(2, MAX_PLAYERS + 1):
                        self.db.add(
                            _new_ai_player(
                                room_id,
                                slot,
                                slot,
                                now,
                                display_name=f"AI {slot - 1}",
                            )
                        )
                    await self.db.flush()

                    room.host_player_id = player_id
                    room.room_revision = 1
                    await self.db.flush()
                    await self._notify(room_id, room.room_revision, "room.created")
                snapshot = await self.get_snapshot(code)
                creator_snapshot = next(
                    player for player in snapshot.players if player.player_id == player_id
                )
                return RoomMutationResult(
                    room=snapshot,
                    player=creator_snapshot,
                    reconnect_token=reconnect_token,
                )
            except IntegrityError as exc:
                if "uq_rooms_code" not in str(exc) and "rooms_code" not in str(exc):
                    raise

        raise RoomServiceError(
            "ROOM_CODE_GENERATION_FAILED",
            "Could not generate a unique room code.",
        )

    async def join_room(
        self,
        room_code: str,
        display_name: str | None = None,
    ) -> RoomMutationResult:
        code = normalize_room_code(room_code)
        reconnect_token = generate_reconnect_token()
        reconnect_hash = hash_secret(reconnect_token)

        async with self.db.begin():
            room = await self._lock_room_by_code(code)
            if room is None:
                raise RoomServiceError("ROOM_NOT_FOUND", "Room not found.")
            if room.status != "lobby":
                raise RoomServiceError("ROOM_NOT_LOBBY", "Room is not accepting players.")

            players = (
                await self.db.scalars(
                    select(RoomPlayer).where(
                        RoomPlayer.room_id == room.id,
                        RoomPlayer.presence != "left",
                    )
                    .order_by(RoomPlayer.slot)
                )
            ).all()
            if len(players) >= MAX_PLAYERS:
                ai_to_replace = next(
                    (player for player in players if player.kind == "ai"),
                    None,
                )
                if ai_to_replace is None:
                    raise RoomServiceError("ROOM_FULL", "Room is full.")
                await self.db.delete(ai_to_replace)
                await self.db.flush()
                players.remove(ai_to_replace)

            active_slots = [player.slot for player in players]
            slot = allocate_lowest_slot(active_slots)
            join_order = max((player.join_order for player in players), default=0) + 1
            player_id = uuid4()
            now = await self._database_clock_timestamp()

            joined = RoomPlayer(
                id=player_id,
                room_id=room.id,
                kind="human",
                display_name=get_display_name(display_name, player_id),
                slot=slot,
                join_order=join_order,
                presence="reconnecting",
                is_host=False,
                reconnect_token_hash=reconnect_hash,
                reconnect_grace_expires_at=grace_deadline(
                    now,
                    self.reconnect_grace_seconds,
                ),
                last_seen_at=now,
                roster_locked_at=None,
                left_at=None,
                created_at=now,
            )
            self.db.add(joined)
            await self.db.flush()

            if room.host_player_id is None:
                await self._elect_host_locked(room)

            room.room_revision += 1
            await self.db.flush()
            await self._notify(room.id, room.room_revision, "room.player_joined")

        snapshot = await self.get_snapshot(code)
        player_snapshot = next(
            player for player in snapshot.players if player.player_id == player_id
        )
        return RoomMutationResult(
            room=snapshot,
            player=player_snapshot,
            reconnect_token=reconnect_token,
        )

    async def get_snapshot(self, room_code: str) -> RoomSnapshotOut:
        code = normalize_room_code(room_code)
        async with self.db.begin():
            room = await self._lock_room_by_code(code)
            if room is None:
                raise RoomServiceError("ROOM_NOT_FOUND", "Room not found.")
            players = (
                await self.db.scalars(
                    select(RoomPlayer)
                    .where(RoomPlayer.room_id == room.id)
                    .order_by(RoomPlayer.join_order)
                )
            ).all()
            return self._snapshot_from_rows(room, players)

    async def get_room_id_by_code(self, room_code: str) -> UUID:
        code = normalize_room_code(room_code)
        async with self.db.begin():
            room_id = await self.db.scalar(
                select(Room.id).where(Room.code == code)
            )
            if room_id is None:
                raise RoomServiceError("ROOM_NOT_FOUND", "Room not found.")
            return room_id

    async def get_snapshot_by_id(self, room_id: UUID) -> RoomSnapshotOut | None:
        async with self.db.begin():
            room = await self._lock_room_by_id(room_id)
            if room is None:
                return None
            return await self._snapshot_locked(room)

    async def get_authorized_snapshot(
        self,
        room_code: str,
        reconnect_token: str,
    ) -> RoomSnapshotOut:
        code = normalize_room_code(room_code)
        token_hash = hash_secret(reconnect_token)

        async with self.db.begin():
            room = await self._lock_room_by_code(code)
            if room is None:
                raise RoomServiceError("ROOM_NOT_FOUND", "Room not found.")
            if await self._authenticate_human_locked(room.id, token_hash) is None:
                raise RoomServiceError(
                    "INVALID_RECONNECT_CREDENTIAL",
                    "Invalid reconnect credential.",
                )
            return await self._snapshot_locked(room)

    async def issue_websocket_ticket(
        self,
        room_code: str,
        reconnect_token: str,
        connection_session_id: UUID,
    ) -> WsTicketResponse:
        if not isinstance(connection_session_id, UUID):
            raise RoomServiceError("INVALID_REQUEST", "Connection session ID must be a UUID.")
        code = normalize_room_code(room_code)
        token_hash = hash_secret(reconnect_token)
        expired_reconnect = False
        response: WsTicketResponse | None = None

        async with self.db.begin():
            room = await self._lock_room_by_code(code)
            if room is None:
                raise RoomServiceError("ROOM_NOT_FOUND", "Room not found.")
            if room.status == "closed":
                raise RoomServiceError("ROOM_CLOSED", "Room is closed.")
            player = await self._authenticate_human_locked(room.id, token_hash)
            if player is None:
                raise RoomServiceError(
                    "INVALID_RECONNECT_CREDENTIAL",
                    "Invalid reconnect credential.",
                )

            if player.presence == "connected":
                await self._expire_stale_player_sessions_locked(room, player)
            now = await self._database_clock_timestamp()
            if (
                player.presence == "reconnecting"
                and player.reconnect_grace_expires_at is not None
                and grace_expired(player.reconnect_grace_expires_at, now)
            ):
                previous_host_id = room.host_player_id
                await self._expire_player_locked(room, player, now)
                await self.db.flush()
                await self._notify(
                    room.id,
                    room.room_revision,
                    self._membership_event_type(
                        room,
                        previous_host_id,
                        "room.player_left",
                    ),
                )
                await self._sync_auction_room_change_locked(
                    room,
                    changed_player_id=player.id,
                )
                expired_reconnect = True
            else:
                raw_ticket = generate_websocket_ticket()
                expires_at = ticket_expiry(now, self.ws_ticket_lifetime_seconds)
                previous_ticket = await self.db.scalar(
                    select(RoomWsTicket)
                    .where(
                        RoomWsTicket.room_id == room.id,
                        RoomWsTicket.player_id == player.id,
                        RoomWsTicket.connection_session_id == connection_session_id,
                    )
                    .with_for_update()
                    .execution_options(populate_existing=True)
                )
                if previous_ticket is not None:
                    if previous_ticket.used_at is not None:
                        raise RoomServiceError(
                            "INVALID_REQUEST",
                            "Connection session ID has already been used.",
                        )
                    await self.db.delete(previous_ticket)
                    await self.db.flush()

                self.db.add(
                    RoomWsTicket(
                        id=uuid4(),
                        room_id=room.id,
                        player_id=player.id,
                        connection_session_id=connection_session_id,
                        ticket_hash=hash_secret(raw_ticket),
                        expires_at=expires_at,
                        used_at=None,
                        created_at=now,
                    )
                )
                await self.db.flush()
                response = WsTicketResponse(
                    ticket=raw_ticket,
                    connection_session_id=connection_session_id,
                    expires_at=expires_at,
                )

        if expired_reconnect:
            raise RoomServiceError("RECONNECT_EXPIRED", "Reconnect grace expired.")
        if response is None:
            raise RoomServiceError("ROOM_OPERATION_FAILED", "Ticket issuance failed.")
        return response

    async def consume_websocket_ticket(
        self,
        room_id: UUID,
        ticket: str,
        connection_session_id: UUID,
        *,
        expected_player_id: UUID | None = None,
    ) -> ConsumedWebSocketTicket:
        if not isinstance(connection_session_id, UUID):
            raise RoomServiceError("INVALID_REQUEST", "Connection session ID must be a UUID.")
        if not ticket:
            raise RoomServiceError("WEBSOCKET_TICKET_INVALID", "WebSocket ticket is invalid.")

        ticket_hash = hash_secret(ticket)
        expired_reconnect = False
        consumed_ticket: RoomWsTicket | None = None

        async with self.db.begin():
            room = await self._lock_room_by_id(room_id)
            candidate = await self.db.scalar(
                select(RoomWsTicket).where(RoomWsTicket.ticket_hash == ticket_hash)
            )
            if candidate is None:
                raise RoomServiceError(
                    "WEBSOCKET_TICKET_INVALID",
                    "WebSocket ticket is invalid.",
                )
            if candidate.room_id != room_id:
                raise RoomServiceError(
                    "WEBSOCKET_TICKET_ROOM_MISMATCH",
                    "WebSocket ticket belongs to another room.",
                )
            if room is None:
                raise RoomServiceError("ROOM_NOT_FOUND", "Room not found.")
            if room.status == "closed":
                raise RoomServiceError("ROOM_CLOSED", "Room is closed.")
            if expected_player_id is not None and candidate.player_id != expected_player_id:
                raise RoomServiceError(
                    "WEBSOCKET_TICKET_PLAYER_MISMATCH",
                    "WebSocket ticket belongs to another player.",
                )
            if candidate.connection_session_id != connection_session_id:
                raise RoomServiceError(
                    "WEBSOCKET_TICKET_SESSION_MISMATCH",
                    "WebSocket ticket belongs to another connection session.",
                )
            if candidate.used_at is not None:
                raise RoomServiceError(
                    "WEBSOCKET_TICKET_CONSUMED",
                    "WebSocket ticket has already been consumed.",
                )

            now = await self._database_clock_timestamp()
            if _as_utc(candidate.expires_at) <= now:
                raise RoomServiceError(
                    "WEBSOCKET_TICKET_EXPIRED",
                    "WebSocket ticket has expired.",
                )

            player = await self.db.scalar(
                select(RoomPlayer)
                .where(
                    RoomPlayer.room_id == room.id,
                    RoomPlayer.id == candidate.player_id,
                    RoomPlayer.kind == "human",
                )
                .with_for_update()
            )
            if player is None or player.presence == "left":
                raise RoomServiceError(
                    "PLAYER_NOT_ACTIVE",
                    "The ticket's player is no longer active.",
                )
            if (
                player.presence == "reconnecting"
                and player.reconnect_grace_expires_at is not None
                and grace_expired(player.reconnect_grace_expires_at, now)
            ):
                previous_host_id = room.host_player_id
                await self._expire_player_locked(room, player, now)
                await self.db.flush()
                await self._notify(
                    room.id,
                    room.room_revision,
                    self._membership_event_type(
                        room,
                        previous_host_id,
                        "room.player_left",
                    ),
                )
                await self._sync_auction_room_change_locked(
                    room,
                    changed_player_id=player.id,
                )
                expired_reconnect = True
            else:
                previous_session = await self.db.scalar(
                    select(RoomPresenceSession)
                    .where(
                        RoomPresenceSession.room_id == room.id,
                        RoomPresenceSession.player_id == player.id,
                        RoomPresenceSession.connection_session_id
                        == connection_session_id,
                    )
                    .with_for_update()
                )
                if (
                    previous_session is not None
                    and previous_session.disconnected_at is None
                    and previous_session.lease_expires_at is not None
                    and _as_utc(previous_session.lease_expires_at) > now
                ):
                    raise RoomServiceError(
                        "WEBSOCKET_SESSION_ACTIVE",
                        "The connection session is already active.",
                    )

                valid_player = exists(
                    select(1).where(
                        RoomPlayer.room_id == room.id,
                        RoomPlayer.id == player.id,
                        RoomPlayer.kind == "human",
                        RoomPlayer.presence != "left",
                        or_(
                            RoomPlayer.presence != "reconnecting",
                            RoomPlayer.reconnect_grace_expires_at
                            > func.clock_timestamp(),
                        ),
                    )
                )
                update_result = await self.db.execute(
                    update(RoomWsTicket)
                    .where(
                        RoomWsTicket.id == candidate.id,
                        RoomWsTicket.ticket_hash == ticket_hash,
                        RoomWsTicket.room_id == room.id,
                        RoomWsTicket.player_id == player.id,
                        RoomWsTicket.connection_session_id == connection_session_id,
                        RoomWsTicket.used_at.is_(None),
                        RoomWsTicket.expires_at > func.clock_timestamp(),
                        valid_player,
                    )
                    .values(used_at=func.clock_timestamp())
                    .returning(RoomWsTicket)
                )
                consumed_ticket = update_result.scalar_one_or_none()

                if consumed_ticket is None:
                    now = await self._database_clock_timestamp()
                    if (
                        player.presence == "reconnecting"
                        and player.reconnect_grace_expires_at is not None
                        and grace_expired(player.reconnect_grace_expires_at, now)
                    ):
                        previous_host_id = room.host_player_id
                        await self._expire_player_locked(room, player, now)
                        await self.db.flush()
                        await self._notify(
                            room.id,
                            room.room_revision,
                            self._membership_event_type(
                                room,
                                previous_host_id,
                                "room.player_left",
                            ),
                        )
                        expired_reconnect = True
                    else:
                        ticket_state = (
                            await self.db.execute(
                                select(
                                    RoomWsTicket.used_at,
                                    RoomWsTicket.expires_at,
                                ).where(RoomWsTicket.id == candidate.id)
                            )
                        ).one()
                        if ticket_state.used_at is not None:
                            raise RoomServiceError(
                                "WEBSOCKET_TICKET_CONSUMED",
                                "WebSocket ticket has already been consumed.",
                            )
                        if _as_utc(ticket_state.expires_at) <= now:
                            raise RoomServiceError(
                                "WEBSOCKET_TICKET_EXPIRED",
                                "WebSocket ticket has expired.",
                            )
                        raise RoomServiceError(
                            "WEBSOCKET_TICKET_INVALID",
                            "WebSocket ticket is invalid.",
                        )

                if consumed_ticket is not None:
                    await self.db.execute(
                        pg_insert(RoomPresenceSession)
                        .values(
                            id=uuid4(),
                            room_id=room.id,
                            player_id=player.id,
                            connection_session_id=connection_session_id,
                            connected_at=func.clock_timestamp(),
                            disconnected_at=None,
                            lease_expires_at=(
                                func.clock_timestamp()
                                + timedelta(seconds=self.presence_lease_seconds)
                            ),
                            last_heartbeat_at=func.clock_timestamp(),
                        )
                        .on_conflict_do_update(
                            index_elements=[
                                RoomPresenceSession.room_id,
                                RoomPresenceSession.player_id,
                                RoomPresenceSession.connection_session_id,
                            ],
                            set_={
                                "connected_at": func.clock_timestamp(),
                                "disconnected_at": None,
                                "lease_expires_at": (
                                    func.clock_timestamp()
                                    + timedelta(seconds=self.presence_lease_seconds)
                                ),
                                "last_heartbeat_at": func.clock_timestamp(),
                            },
                        )
                    )

                    was_connected = player.presence == "connected"
                    previous_host_id = room.host_player_id
                    player.presence = "connected"
                    player.reconnect_grace_expires_at = None
                    player.last_seen_at = now
                    if room.host_player_id is None:
                        await self._elect_host_locked(room)

                    if not was_connected or room.host_player_id != previous_host_id:
                        room.room_revision += 1
                        await self.db.flush()
                        event_type = (
                            "room.host_changed"
                            if room.host_player_id != previous_host_id
                            else "room.presence_changed"
                        )
                        await self._notify(room.id, room.room_revision, event_type)
                    if not was_connected:
                        await self._sync_auction_room_change_locked(
                            room,
                            changed_player_id=player.id,
                        )
                    else:
                        await self._sync_auction_room_change_locked(room)

        if expired_reconnect:
            raise RoomServiceError("RECONNECT_EXPIRED", "Reconnect grace expired.")
        if consumed_ticket is None:
            raise RoomServiceError(
                "WEBSOCKET_TICKET_INVALID",
                "WebSocket ticket is invalid.",
            )
        if consumed_ticket.used_at is None:
            raise RoomServiceError(
                "ROOM_OPERATION_FAILED",
                "Consumed ticket state was not returned by PostgreSQL.",
            )
        return ConsumedWebSocketTicket(
            id=consumed_ticket.id,
            room_id=consumed_ticket.room_id,
            player_id=consumed_ticket.player_id,
            connection_session_id=consumed_ticket.connection_session_id,
            expires_at=_as_utc(consumed_ticket.expires_at),
            used_at=_as_utc(consumed_ticket.used_at),
            created_at=_as_utc(consumed_ticket.created_at),
        )

    async def close_presence_session(
        self,
        room_id: UUID,
        player_id: UUID,
        connection_session_id: UUID,
    ) -> bool:
        if not isinstance(connection_session_id, UUID):
            raise RoomServiceError("INVALID_REQUEST", "Connection session ID must be a UUID.")

        async with self.db.begin():
            room = await self._lock_room_by_id(room_id)
            if room is None:
                return False
            player = await self.db.scalar(
                select(RoomPlayer)
                .where(RoomPlayer.room_id == room.id, RoomPlayer.id == player_id)
                .with_for_update()
            )
            if player is None:
                return False

            closed_session = await self.db.scalar(
                update(RoomPresenceSession)
                .where(
                    RoomPresenceSession.room_id == room.id,
                    RoomPresenceSession.player_id == player.id,
                    RoomPresenceSession.connection_session_id == connection_session_id,
                    RoomPresenceSession.disconnected_at.is_(None),
                )
                .values(
                    disconnected_at=func.clock_timestamp(),
                    lease_expires_at=None,
                )
                .returning(RoomPresenceSession.id)
            )
            if closed_session is None or player.kind != "human" or player.presence == "left":
                return closed_session is not None

            has_active_session = await self._has_valid_active_session(room.id, player.id)
            if not has_active_session and player.presence == "connected":
                player.presence = "reconnecting"
                now = await self._database_clock_timestamp()
                player.reconnect_grace_expires_at = grace_deadline(
                    now,
                    self.reconnect_grace_seconds,
                )
                room.room_revision += 1
                await self.db.flush()
                await self._notify(room.id, room.room_revision, "room.presence_changed")
                await self._sync_auction_room_change_locked(
                    room,
                    changed_player_id=player.id,
                )

            return True

    async def refresh_presence_lease(
        self,
        room_id: UUID,
        player_id: UUID,
        connection_session_id: UUID,
    ) -> bool:
        if not isinstance(connection_session_id, UUID):
            raise RoomServiceError("INVALID_REQUEST", "Connection session ID must be a UUID.")

        async with self.db.begin():
            room = await self._lock_room_by_id(room_id)
            if room is None or room.status == "closed":
                return False

            refreshed_session_id = await self.db.scalar(
                update(RoomPresenceSession)
                .where(
                    RoomPresenceSession.room_id == room.id,
                    RoomPresenceSession.player_id == player_id,
                    RoomPresenceSession.connection_session_id == connection_session_id,
                    RoomPresenceSession.disconnected_at.is_(None),
                    RoomPresenceSession.lease_expires_at > func.clock_timestamp(),
                    exists(
                        select(1).where(
                            RoomPlayer.room_id == room.id,
                            RoomPlayer.id == player_id,
                            RoomPlayer.kind == "human",
                            RoomPlayer.presence == "connected",
                        )
                    ),
                )
                .values(
                    lease_expires_at=(
                        func.clock_timestamp()
                        + timedelta(seconds=self.presence_lease_seconds)
                    ),
                    last_heartbeat_at=func.clock_timestamp(),
                )
                .returning(RoomPresenceSession.id)
            )
            return refreshed_session_id is not None

    async def reconcile_presence_sessions(self) -> int:
        async with self.db.begin():
            expired_room_ids = (
                await self.db.scalars(
                    select(RoomPresenceSession.room_id)
                    .where(
                        RoomPresenceSession.disconnected_at.is_(None),
                        RoomPresenceSession.lease_expires_at <= func.clock_timestamp(),
                    )
                    .distinct()
                    .order_by(RoomPresenceSession.room_id)
                )
            ).all()
            connected_without_session_room_ids = (
                await self.db.scalars(
                    select(RoomPlayer.room_id)
                    .where(
                        RoomPlayer.kind == "human",
                        RoomPlayer.presence == "connected",
                        ~exists(
                            select(1).where(
                                RoomPresenceSession.room_id == RoomPlayer.room_id,
                                RoomPresenceSession.player_id == RoomPlayer.id,
                                RoomPresenceSession.disconnected_at.is_(None),
                                RoomPresenceSession.lease_expires_at
                                > func.clock_timestamp(),
                            )
                        ),
                    )
                    .distinct()
                    .order_by(RoomPlayer.room_id)
                )
            ).all()
            room_ids = sorted(set(expired_room_ids) | set(connected_without_session_room_ids))

        reconciled_sessions = 0
        for room_id in room_ids:
            async with self.db.begin():
                room = await self._lock_room_by_id(room_id)
                if room is None:
                    continue

                expired_player_ids = (
                    await self.db.scalars(
                        update(RoomPresenceSession)
                        .where(
                            RoomPresenceSession.room_id == room.id,
                            RoomPresenceSession.disconnected_at.is_(None),
                            RoomPresenceSession.lease_expires_at
                            <= func.clock_timestamp(),
                        )
                        .values(
                            disconnected_at=func.clock_timestamp(),
                            lease_expires_at=None,
                        )
                        .returning(RoomPresenceSession.player_id)
                    )
                ).all()
                reconciled_sessions += len(expired_player_ids)
                visible_change = False
                changed_player_ids: list[UUID] = []

                connected_players = (
                    await self.db.scalars(
                        select(RoomPlayer)
                        .where(
                            RoomPlayer.room_id == room.id,
                            RoomPlayer.kind == "human",
                            RoomPlayer.presence == "connected",
                        )
                        .order_by(RoomPlayer.join_order)
                        .with_for_update()
                    )
                ).all()
                for player in connected_players:
                    if await self._has_valid_active_session(room.id, player.id):
                        continue

                    player.presence = "reconnecting"
                    now = await self._database_clock_timestamp()
                    player.reconnect_grace_expires_at = grace_deadline(
                        now,
                        self.reconnect_grace_seconds,
                    )
                    visible_change = True
                    changed_player_ids.append(player.id)

                if visible_change:
                    room.room_revision += 1
                    await self.db.flush()
                    await self._notify(room.id, room.room_revision, "room.presence_changed")
                    await self._sync_auction_room_change_locked(
                        room,
                        changed_player_ids=changed_player_ids,
                    )

        return reconciled_sessions

    async def leave_room(
        self,
        room_code: str,
        reconnect_token: str,
    ) -> RoomSnapshotOut:
        code = normalize_room_code(room_code)
        token_hash = hash_secret(reconnect_token)
        missing_error: RoomServiceError | None = None

        async with self.db.begin():
            room = await self._lock_room_by_code(code)
            if room is None:
                raise RoomServiceError("ROOM_NOT_FOUND", "Room not found.")
            if room.status == "closed":
                raise RoomServiceError("ROOM_CLOSED", "Room is closed.")

            previous_host_id = room.host_player_id
            changed_player_ids: list[UUID] = []
            grace_changed = await self._expire_due_players_locked(
                room,
                bump_revision=False,
                changed_player_ids=changed_player_ids,
            )
            player = await self._authenticate_human_locked(room.id, token_hash)
            if player is None:
                if grace_changed:
                    room.room_revision += 1
                    await self.db.flush()
                    await self._notify(
                        room.id,
                        room.room_revision,
                        self._membership_event_type(
                            room,
                            previous_host_id,
                            "room.grace_expired",
                        ),
                    )
                    await self._sync_auction_room_change_locked(
                        room,
                        changed_player_ids=changed_player_ids,
                    )
                    missing_error = RoomServiceError(
                        "RECONNECT_EXPIRED",
                        "Reconnect grace expired.",
                    )
                else:
                    missing_error = RoomServiceError(
                        "INVALID_RECONNECT_CREDENTIAL",
                        "Invalid reconnect credential.",
                    )
            elif player.presence == "left":
                missing_error = RoomServiceError("PLAYER_NOT_ACTIVE", "Player is not active.")
            else:
                was_host = player.is_host or room.host_player_id == player.id
                await self._disconnect_player_sessions_locked(room.id, player.id)
                player.presence = "left"
                player.reconnect_token_hash = None
                player.reconnect_grace_expires_at = None
                player.left_at = await self._database_clock_timestamp()
                player.is_host = False
                changed_player_ids.append(player.id)

                if room.status == "lobby" and player.kind == "human":
                    remaining_humans = (
                        await self.db.scalars(
                            select(RoomPlayer).where(
                                RoomPlayer.room_id == room.id,
                                RoomPlayer.kind == "human",
                                RoomPlayer.presence != "left",
                            )
                        )
                    ).all()
                    if not remaining_humans:
                        room.status = "closed"
                        room.closed_at = player.left_at
                        room.host_player_id = None

                if room.status != "closed" and was_host:
                    await self._elect_host_locked(room)

                room.room_revision += 1
                await self.db.flush()
                await self._sync_auction_room_change_locked(
                    room,
                    changed_player_ids=changed_player_ids,
                )
                await self._notify(
                    room.id,
                    room.room_revision,
                    self._membership_event_type(
                        room,
                        previous_host_id,
                        "room.player_left",
                    ),
                )

        if missing_error is not None:
            raise missing_error

        return await self.get_snapshot(code)

    async def update_display_name(
        self,
        room_code: str,
        reconnect_token: str,
        display_name: str | None,
    ) -> RoomSnapshotOut:
        code = normalize_room_code(room_code)
        token_hash = hash_secret(reconnect_token)

        async with self.db.begin():
            room = await self._lock_room_by_code(code)
            if room is None:
                raise RoomServiceError("ROOM_NOT_FOUND", "Room not found.")
            if room.status != "lobby":
                raise RoomServiceError("ROOM_NOT_LOBBY", "Display names are lobby-only.")

            player = await self._authenticate_human_locked(room.id, token_hash)
            if player is None:
                raise RoomServiceError(
                    "INVALID_RECONNECT_CREDENTIAL",
                    "Invalid reconnect credential.",
                )
            player.display_name = get_display_name(display_name, player.id)
            room.room_revision += 1
            await self.db.flush()
            await self._notify(room.id, room.room_revision, "room.player_updated")

        return await self.get_snapshot(code)

    async def add_ai_player(
        self,
        room_code: str,
        reconnect_token: str,
        display_name: str | None = None,
        strategy_id: str = "balanced",
    ) -> RoomSnapshotOut:
        code = normalize_room_code(room_code)
        token_hash = hash_secret(reconnect_token)

        async with self.db.begin():
            room = await self._lock_room_by_code(code)
            if room is None:
                raise RoomServiceError("ROOM_NOT_FOUND", "Room not found.")
            if room.status != "lobby":
                raise RoomServiceError("ROOM_NOT_LOBBY", "AI players are lobby-only.")

            host = await self._authenticate_human_locked(room.id, token_hash)
            if host is None or not host.is_host or room.host_player_id != host.id:
                raise RoomServiceError("HOST_REQUIRED", "Current host permission required.")

            players = (
                await self.db.scalars(
                    select(RoomPlayer).where(
                        RoomPlayer.room_id == room.id,
                        RoomPlayer.presence != "left",
                    )
                )
            ).all()
            if len(players) >= 8:
                raise RoomServiceError("ROOM_FULL", "Room is full.")

            slot = allocate_lowest_slot([player.slot for player in players])
            join_order = max((player.join_order for player in players), default=0) + 1
            now = await self._database_clock_timestamp()
            ai = _new_ai_player(
                room.id,
                slot,
                join_order,
                now,
                display_name,
                strategy_id,
            )
            self.db.add(ai)
            await self.db.flush()
            room.room_revision += 1
            await self.db.flush()
            await self._notify(room.id, room.room_revision, "room.ai_added")

        return await self.get_snapshot(code)

    async def remove_ai_player(
        self,
        room_code: str,
        reconnect_token: str,
        player_id: UUID,
    ) -> RoomSnapshotOut:
        code = normalize_room_code(room_code)
        token_hash = hash_secret(reconnect_token)

        async with self.db.begin():
            room = await self._lock_room_by_code(code)
            if room is None:
                raise RoomServiceError("ROOM_NOT_FOUND", "Room not found.")
            if room.status != "lobby":
                raise RoomServiceError("ROOM_NOT_LOBBY", "AI players are lobby-only.")

            host = await self._authenticate_human_locked(room.id, token_hash)
            if host is None or not host.is_host or room.host_player_id != host.id:
                raise RoomServiceError("HOST_REQUIRED", "Current host permission required.")

            ai = await self.db.scalar(
                select(RoomPlayer).where(
                    RoomPlayer.room_id == room.id,
                    RoomPlayer.id == player_id,
                )
            )
            if ai is None:
                raise RoomServiceError("PLAYER_NOT_ACTIVE", "AI player not found.")
            if ai.kind != "ai":
                raise RoomServiceError("INVALID_REQUEST", "Player is not an AI.")
            if ai.presence == "left":
                raise RoomServiceError("PLAYER_NOT_ACTIVE", "AI player is not active.")

            await self.db.delete(ai)
            await self.db.flush()
            room.room_revision += 1
            await self.db.flush()
            await self._notify(room.id, room.room_revision, "room.ai_removed")

        return await self.get_snapshot(code)

    async def initialize_room(
        self,
        room_code: str,
        reconnect_token: str,
    ) -> RoomSnapshotOut:
        code = normalize_room_code(room_code)
        token_hash = hash_secret(reconnect_token)
        initialization_error: RoomServiceError | None = None

        async with self.db.begin():
            room = await self._lock_room_by_code(code)
            if room is None:
                raise RoomServiceError("ROOM_NOT_FOUND", "Room not found.")
            if room.status != "lobby":
                if room.status == "initialized":
                    host = await self._authenticate_human_locked(room.id, token_hash)
                    if host is None or not host.is_host or room.host_player_id != host.id:
                        raise RoomServiceError("HOST_REQUIRED", "Current host permission required.")
                    return await self._snapshot_locked(room)
                raise RoomServiceError("ROOM_CLOSED", "Room is closed.")

            host = await self._authenticate_human_locked(room.id, token_hash)
            if host is None or not host.is_host or room.host_player_id != host.id:
                raise RoomServiceError("HOST_REQUIRED", "Current host permission required.")
            players = (
                await self.db.scalars(
                    select(RoomPlayer).where(
                        RoomPlayer.room_id == room.id,
                        RoomPlayer.presence != "left",
                    )
                )
            ).all()
            if len(players) < 1 or len(players) > 8:
                raise RoomServiceError("INVALID_REQUEST", "Invalid active player count.")
            connected_humans: list[RoomPlayer] = []
            for player in players:
                if player.kind != "human" or player.presence != "connected":
                    continue
                if await self._has_valid_active_session(room.id, player.id):
                    connected_humans.append(player)
                else:
                    await self._expire_stale_player_sessions_locked(room, player)
            if not connected_humans:
                initialization_error = RoomServiceError(
                    "INVALID_REQUEST",
                    "At least one connected human is required.",
                )
            else:
                now = await self._database_clock_timestamp()
                room.status = "initialized"
                room.initialized_at = now
                for player in players:
                    player.roster_locked_at = now
                room.room_revision += 1
                await self.db.flush()
                await self._notify(room.id, room.room_revision, "room.initialized")

        if initialization_error is not None:
            raise initialization_error
        return await self.get_snapshot(code)

    async def reconnect_room(
        self,
        room_code: str,
        reconnect_token: str,
    ) -> RoomMutationResult:
        code = normalize_room_code(room_code)
        token_hash = hash_secret(reconnect_token)
        expired_reconnect = False

        async with self.db.begin():
            room = await self._lock_room_by_code(code)
            if room is None:
                raise RoomServiceError("ROOM_NOT_FOUND", "Room not found.")
            if room.status == "closed":
                raise RoomServiceError("ROOM_CLOSED", "Room is closed.")

            player = await self._authenticate_human_locked(
                room.id,
                token_hash,
                include_left=False,
            )
            if player is None:
                raise RoomServiceError(
                    "INVALID_RECONNECT_CREDENTIAL",
                    "Invalid reconnect credential.",
                )

            now = await self._database_clock_timestamp()
            if player.presence == "reconnecting":
                if player.reconnect_grace_expires_at is None:
                    raise RoomServiceError("INVALID_REQUEST", "Missing reconnect grace deadline.")
                if grace_expired(player.reconnect_grace_expires_at, now):
                    previous_host_id = room.host_player_id
                    await self._expire_player_locked(room, player, now)
                    await self.db.flush()
                    await self._notify(
                        room.id,
                        room.room_revision,
                        self._membership_event_type(
                            room,
                            previous_host_id,
                            "room.player_left",
                        ),
                    )
                    expired_reconnect = True
            elif player.presence == "connected":
                presence_changed = await self._expire_stale_player_sessions_locked(
                    room,
                    player,
                )
                if presence_changed:
                    await self._sync_auction_room_change_locked(
                        room,
                        changed_player_id=player.id,
                    )

            if expired_reconnect:
                pass
            elif player.presence in ("connected", "reconnecting"):
                snapshot = await self._snapshot_locked(room)
                return RoomMutationResult(
                    room=snapshot,
                    player=next(
                        item
                        for item in snapshot.players
                        if item.player_id == player.id
                    ),
                )

        if expired_reconnect:
            raise RoomServiceError("RECONNECT_EXPIRED", "Reconnect grace expired.")

        snapshot = await self.get_snapshot(code)
        player_snapshot = next(
            item for item in snapshot.players if item.player_id == player.id
        )
        return RoomMutationResult(
            room=snapshot,
            player=player_snapshot,
        )

    async def reconcile_grace(self, now: datetime | None = None) -> int:
        async with self.db.begin():
            if now is None:
                room_ids = (
                    await self.db.scalars(
                        select(RoomPlayer.room_id)
                        .where(
                            RoomPlayer.presence == "reconnecting",
                            RoomPlayer.reconnect_grace_expires_at
                            <= func.clock_timestamp(),
                        )
                        .distinct()
                        .order_by(RoomPlayer.room_id)
                    )
                ).all()
            else:
                reconciliation_time = _as_utc(now)
                room_ids = (
                    await self.db.scalars(
                        select(RoomPlayer.room_id)
                        .where(
                            RoomPlayer.presence == "reconnecting",
                            RoomPlayer.reconnect_grace_expires_at <= reconciliation_time,
                        )
                        .distinct()
                        .order_by(RoomPlayer.room_id)
                    )
                ).all()
        reconciled_rooms = 0
        for room_id in room_ids:
            async with self.db.begin():
                room = (
                    await self.db.execute(
                        select(Room).where(Room.id == room_id).with_for_update()
                    )
                ).scalar_one_or_none()
                if room is None:
                    continue
                previous_host_id = room.host_player_id
                room_check_time = (
                    _as_utc(now)
                    if now is not None
                    else await self._database_clock_timestamp()
                )
                expired_player_ids: list[UUID] = []
                changed = await self._expire_due_players_locked(
                    room,
                    room_check_time,
                    changed_player_ids=expired_player_ids,
                )
                if changed:
                    reconciled_rooms += 1
                    await self.db.flush()
                    await self._sync_auction_room_change_locked(
                        room,
                        changed_player_ids=expired_player_ids,
                    )
                    await self._notify(
                        room.id,
                        room.room_revision,
                        self._membership_event_type(
                            room,
                            previous_host_id,
                            "room.grace_expired",
                        ),
                    )

        return reconciled_rooms

    async def _lock_room_by_code(self, code: str) -> Room | None:
        return (
            await self.db.execute(
                select(Room).where(Room.code == code).with_for_update()
            )
        ).scalar_one_or_none()

    async def _lock_room_by_id(self, room_id: UUID) -> Room | None:
        return (
            await self.db.execute(
                select(Room).where(Room.id == room_id).with_for_update()
            )
        ).scalar_one_or_none()

    async def _has_valid_active_session(self, room_id: UUID, player_id: UUID) -> bool:
        return bool(
            await self.db.scalar(
                select(
                    exists(
                        select(1).where(
                            RoomPresenceSession.room_id == room_id,
                            RoomPresenceSession.player_id == player_id,
                            RoomPresenceSession.disconnected_at.is_(None),
                            RoomPresenceSession.lease_expires_at
                            > func.clock_timestamp(),
                        )
                    )
                )
            )
        )

    async def _disconnect_player_sessions_locked(
        self,
        room_id: UUID,
        player_id: UUID,
    ) -> None:
        await self.db.execute(
            update(RoomPresenceSession)
            .where(
                RoomPresenceSession.room_id == room_id,
                RoomPresenceSession.player_id == player_id,
                RoomPresenceSession.disconnected_at.is_(None),
            )
            .values(
                disconnected_at=func.clock_timestamp(),
                lease_expires_at=None,
            )
        )

    async def _expire_stale_player_sessions_locked(
        self,
        room: Room,
        player: RoomPlayer,
    ) -> bool:
        await self.db.execute(
            update(RoomPresenceSession)
            .where(
                RoomPresenceSession.room_id == room.id,
                RoomPresenceSession.player_id == player.id,
                RoomPresenceSession.disconnected_at.is_(None),
                RoomPresenceSession.lease_expires_at <= func.clock_timestamp(),
            )
            .values(
                disconnected_at=func.clock_timestamp(),
                lease_expires_at=None,
            )
        )
        if (
            player.presence != "connected"
            or await self._has_valid_active_session(room.id, player.id)
        ):
            return False

        player.presence = "reconnecting"
        now = await self._database_clock_timestamp()
        player.reconnect_grace_expires_at = grace_deadline(
            now,
            self.reconnect_grace_seconds,
        )
        room.room_revision += 1
        await self.db.flush()
        await self._notify(room.id, room.room_revision, "room.presence_changed")
        return True

    async def _database_clock_timestamp(self) -> datetime:
        value = await self.db.scalar(text("SELECT clock_timestamp()"))
        if value is None:
            raise RoomServiceError("DATABASE_ERROR", "Could not read PostgreSQL clock.")
        return _as_utc(value)

    async def _authenticate_human_locked(
        self,
        room_id: UUID,
        reconnect_hash: bytes,
        *,
        include_left: bool = False,
    ) -> RoomPlayer | None:
        return await self._find_human_by_hash(room_id, reconnect_hash)

    async def _find_human_by_hash(
        self,
        room_id: UUID,
        reconnect_hash: bytes,
    ) -> RoomPlayer | None:
        players = (
            await self.db.scalars(
                select(RoomPlayer).where(
                    RoomPlayer.room_id == room_id,
                    RoomPlayer.kind == "human",
                    RoomPlayer.reconnect_token_hash.is_not(None),
                    RoomPlayer.presence != "left",
                )
            )
        ).all()
        for player in players:
            if player.reconnect_token_hash is not None and hmac.compare_digest(
                reconnect_hash,
                player.reconnect_token_hash,
            ):
                return player
        return None

    async def _elect_host_locked(self, room: Room) -> None:
        players = (
            await self.db.scalars(
                select(RoomPlayer)
                .where(
                    RoomPlayer.room_id == room.id,
                    RoomPlayer.kind == "human",
                    RoomPlayer.presence == "connected",
                )
                .order_by(RoomPlayer.join_order)
            )
        ).all()

        for player in players:
            player.is_host = False

        host = players[0] if players else None
        if host is None:
            room.host_player_id = None
            return

        host.is_host = True
        room.host_player_id = host.id

    async def _expire_due_players_locked(
        self,
        room: Room,
        now: datetime | None = None,
        *,
        bump_revision: bool = True,
        changed_player_ids: list[UUID] | None = None,
    ) -> bool:
        reconciliation_time = _as_utc(
            now or await self._database_clock_timestamp()
        )
        players = (
            await self.db.scalars(
                select(RoomPlayer).where(
                    RoomPlayer.room_id == room.id,
                    RoomPlayer.presence == "reconnecting",
                    RoomPlayer.reconnect_grace_expires_at <= reconciliation_time,
                )
                .order_by(RoomPlayer.join_order)
            )
        ).all()
        if not players:
            return False

        host_expired = False
        for player in players:
            await self._disconnect_player_sessions_locked(room.id, player.id)
            was_host = player.is_host or room.host_player_id == player.id
            player.presence = "left"
            player.reconnect_token_hash = None
            player.reconnect_grace_expires_at = None
            player.left_at = reconciliation_time
            player.is_host = False
            host_expired = host_expired or was_host
            if changed_player_ids is not None:
                changed_player_ids.append(player.id)

        if host_expired:
            await self._elect_host_locked(room)

        if room.status == "lobby":
            remaining_humans = (
                await self.db.scalars(
                    select(RoomPlayer).where(
                        RoomPlayer.room_id == room.id,
                        RoomPlayer.kind == "human",
                        RoomPlayer.presence != "left",
                    )
                )
            ).all()
            if not remaining_humans:
                room.status = "closed"
                room.closed_at = reconciliation_time
                room.host_player_id = None

        if bump_revision:
            room.room_revision += 1
        return True

    async def _expire_player_locked(
        self,
        room: Room,
        player: RoomPlayer,
        now: datetime,
    ) -> None:
        await self._disconnect_player_sessions_locked(room.id, player.id)
        was_host = player.is_host or room.host_player_id == player.id
        player.presence = "left"
        player.reconnect_token_hash = None
        player.reconnect_grace_expires_at = None
        player.left_at = now
        player.is_host = False

        if was_host:
            await self._elect_host_locked(room)

        if room.status == "lobby":
            remaining_humans = (
                await self.db.scalars(
                    select(RoomPlayer).where(
                        RoomPlayer.room_id == room.id,
                        RoomPlayer.kind == "human",
                        RoomPlayer.presence != "left",
                    )
                )
            ).all()
            if not remaining_humans:
                room.status = "closed"
                room.closed_at = now
                room.host_player_id = None

        room.room_revision += 1

    @staticmethod
    def _membership_event_type(
        room: Room,
        previous_host_id: UUID | None,
        default_event_type: str,
    ) -> str:
        if room.status == "closed":
            return "room.closed"
        if room.host_player_id != previous_host_id:
            return "room.host_changed"
        return default_event_type

    async def _snapshot_locked(
        self,
        room: Room,
    ) -> RoomSnapshotOut:
        players = (
            await self.db.scalars(
                select(RoomPlayer)
                .where(RoomPlayer.room_id == room.id)
                .order_by(RoomPlayer.join_order)
            )
        ).all()
        return self._snapshot_from_rows(room, players)

    def _snapshot_from_rows(
        self,
        room: Room,
        players: Sequence[RoomPlayer],
    ) -> RoomSnapshotOut:
        player_out = [
            RoomPlayerOut(
                player_id=player.id,
                kind=player.kind,
                display_name=player.display_name,
                slot=player.slot,
                join_order=player.join_order,
                presence=player.presence,
                is_host=player.is_host,
                ai_strategy=player.ai_strategy,
            )
            for player in players
        ]
        active_players = [player for player in players if player.presence != "left"]
        human_count = sum(
            1 for player in active_players if player.kind == "human"
        )
        ai_count = sum(1 for player in active_players if player.kind == "ai")
        return RoomSnapshotOut(
            room_id=room.id,
            code=room.code,
            status=room.status,
            host_player_id=room.host_player_id,
            room_revision=room.room_revision,
            created_at=_as_utc(room.created_at),
            initialized_at=(
                _as_utc(room.initialized_at) if room.initialized_at else None
            ),
            closed_at=_as_utc(room.closed_at) if room.closed_at else None,
            players=player_out,
            human_count=human_count,
            ai_count=ai_count,
        )

    async def _notify(
        self,
        room_id: UUID,
        room_revision: int,
        event_type: str,
    ) -> None:
        event_timestamp = await self._database_clock_timestamp()
        payload = json.dumps(
            {
                "room_id": str(room_id),
                "room_revision": room_revision,
                "event_type": event_type,
                "event_id": f"{room_id}:{room_revision}",
                "timestamp": event_timestamp.astimezone(UTC).isoformat().replace(
                    "+00:00",
                    "Z",
                ),
            },
            separators=(",", ":"),
        )
        await self.db.execute(
            text("SELECT pg_notify(:channel, :payload)"),
            {
                "channel": "pokedraft_room_events",
                "payload": payload,
            },
        )

    async def _sync_auction_room_change_locked(
        self,
        room: Room,
        *,
        changed_player_id: UUID | None = None,
        changed_player_ids: Sequence[UUID] | None = None,
    ) -> None:
        from app.services.auction import apply_room_auction_transition

        await apply_room_auction_transition(
            self.db,
            room,
            changed_player_id=changed_player_id,
            changed_player_ids=changed_player_ids,
        )
