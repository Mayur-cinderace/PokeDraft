import hashlib
import hmac
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import exists, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.auction import (
    AUCTION_RULESET,
    AuctionDomainError,
    AuctionPoolEntry,
    AuctionState,
    LotProfile,
    arrange_initial_pool,
    calculate_available_credits,
    is_deadline_expired,
    is_player_passed,
    lot_deadline,
    maximum_bid,
    minimum_next_bid,
    next_lot_attempt,
    record_pass,
    validate_auction_transition,
    validate_award,
    validate_bid,
    validate_lot_transition,
    validate_pass,
    validate_roster_add,
)
from app.models.auction import (
    AiDecision,
    AuctionAction,
    AuctionBid,
    AuctionCreditLedger,
    AuctionLot,
    AuctionParticipant,
    AuctionPoolItem,
    AuctionRequest,
    AuctionRoster,
    AuctionSession,
)
from app.models.pokemon_data import (
    DatasetVersion,
    PokemonEligibility,
    PokemonForm,
    PokemonType,
)
from app.models.room import Room, RoomPlayer, RoomPresenceSession
from app.models.valuation import PokemonValuation, ValuationVersion
from app.schemas.auction import (
    AuctionErrorOut,
    AuctionHistoryItemOut,
    AuctionHistoryOut,
    AuctionParticipantOut,
    AuctionSnapshotOut,
    BidResponseOut,
    CurrentLotOut,
    PassResponseOut,
    PoolSummaryOut,
    RosterEntryOut,
    ValuationSnapshotOut,
)
from app.services.auction_valuation import build_auction_pool
from app.services.room import (
    RoomDomainError,
    RoomService,
    hash_secret,
    normalize_room_code,
)

AUCTION_NOTIFICATION_CHANNEL = "pokedraft_auction_events"

_ERROR_STATUS = {
    "INVALID_REQUEST": 400,
    "INVALID_ROOM_CODE": 400,
    "INVALID_BID_AMOUNT": 400,
    "BID_NOT_MULTIPLE_OF_5": 400,
    "INVALID_IDEMPOTENCY_KEY": 400,
    "UNAUTHORIZED_PLAYER": 401,
    "HOST_REQUIRED": 403,
    "AI_CANNOT_BID": 403,
    "PLAYER_NOT_IN_ROOM": 403,
    "ROOM_NOT_FOUND": 404,
    "AUCTION_NOT_FOUND": 404,
    "LOT_NOT_FOUND": 404,
    "ROOM_NOT_INITIALIZED": 409,
    "AUCTION_ALREADY_EXISTS": 409,
    "AUCTION_NOT_READY": 409,
    "AUCTION_NOT_RUNNING": 409,
    "AUCTION_REVISION_CONFLICT": 409,
    "LOT_NOT_CURRENT": 409,
    "LOT_EXPIRED": 409,
    "BID_TOO_LOW": 409,
    "INSUFFICIENT_CREDITS": 409,
    "ROSTER_FULL": 409,
    "PLAYER_NOT_CONNECTED": 409,
    "PLAYER_LEFT": 409,
    "PLAYER_PASSED": 409,
    "CURRENT_LEADER_CANNOT_BID": 409,
    "CURRENT_LEADER_CANNOT_PASS": 409,
    "IDEMPOTENCY_KEY_REUSED": 409,
    "CONCURRENCY_CONFLICT": 409,
    "ROOM_CLOSED": 410,
    "AUCTION_TERMINAL": 410,
    "VALUATION_UNAVAILABLE": 503,
    "DATABASE_ERROR": 503,
    "AUCTION_OPERATION_FAILED": 500,
}


# A pass at this sequence outlasts every later bid on the same lot.
FULL_PASS_SEQUENCE = 1_000_000


class AuctionServiceError(RuntimeError):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        current_auction_revision: int | None = None,
        minimum_next_bid: int | None = None,
        snapshot: AuctionSnapshotOut | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = _ERROR_STATUS.get(code, 500)
        self.current_auction_revision = current_auction_revision
        self.minimum_next_bid = minimum_next_bid
        self.snapshot = snapshot


@dataclass(frozen=True, slots=True)
class AuctionServiceResult:
    status_code: int
    body: dict[str, Any]


def _request_fingerprint(operation: str, room_code: str, body: dict[str, Any]) -> bytes:
    suffix = {"auction": "", "bid": "/bids"}.get(operation, f"/{operation}")
    canonical = json.dumps(
        {
            "method": "POST",
            "path": f"/api/rooms/{room_code}/auction{suffix}",
            "body": body,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    return hashlib.sha256(canonical).digest()


def _error(
    code: str,
    message: str,
    *,
    current_auction_revision: int | None = None,
    minimum_next_bid: int | None = None,
    snapshot: AuctionSnapshotOut | None = None,
) -> AuctionServiceError:
    return AuctionServiceError(
        code,
        message,
        current_auction_revision=current_auction_revision,
        minimum_next_bid=minimum_next_bid,
        snapshot=snapshot,
    )


def _domain_error(
    exc: AuctionDomainError,
    *,
    minimum_bid: int | None = None,
) -> AuctionServiceError:
    messages = {
        "INVALID_BID_AMOUNT": "Bid amount must be a positive integer.",
        "INSUFFICIENT_CREDITS": "The player does not have enough available credits.",
        "BID_TOO_LOW": "The bid is below the minimum accepted amount.",
        "PLAYER_PASSED": "Another player must bid before re-entry.",
        "ROSTER_FULL": "The player's roster already has ten Pokémon.",
        "INVALID_AUCTION_TRANSITION": "The auction cannot make that state transition.",
    }
    return _error(
        exc.code,
        messages.get(exc.code, exc.message),
        minimum_next_bid=minimum_bid,
    )


class AuctionService:
    """Transactional auction commands over the PostgreSQL-authoritative room state."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.rooms = RoomService(db)

    async def create_auction(
        self,
        room_code: str,
        reconnect_token: str,
        idempotency_key: UUID,
    ) -> AuctionServiceResult:
        code = self._normalize_code(room_code)
        credential_hash = hash_secret(reconnect_token)
        async with self.db.begin():
            room = await self.rooms._lock_room_by_code(code)
            if room is None:
                raise _error("ROOM_NOT_FOUND", "Room not found.")
            if room.status == "closed":
                raise _error("ROOM_CLOSED", "Room is closed.")
            actor = await self._authenticate(room, credential_hash)
            request, replay = await self._begin_request(
                room=room,
                actor=actor,
                operation="create",
                key=idempotency_key,
                fingerprint=_request_fingerprint("auction", code, {}),
            )
            if replay is not None:
                return replay

            mutation_started = False
            try:
                await self._require_connected_host(room, actor)
                if room.status != "initialized":
                    raise _error(
                        "ROOM_NOT_INITIALIZED",
                        "The room must be initialized before creating an auction.",
                    )
                existing = await self.db.scalar(
                    select(AuctionSession).where(AuctionSession.room_id == room.id)
                )
                if existing is not None:
                    snapshot = await self._snapshot_locked(room, existing)
                    raise _error(
                        "AUCTION_ALREADY_EXISTS",
                        "An auction has already been created for this room.",
                        current_auction_revision=existing.auction_revision,
                        snapshot=snapshot,
                    )

                players = (
                    await self.db.scalars(
                        select(RoomPlayer)
                        .where(
                            RoomPlayer.room_id == room.id,
                            RoomPlayer.roster_locked_at.is_not(None),
                        )
                        .order_by(RoomPlayer.id)
                        .with_for_update()
                    )
                ).all()
                if not players or len(players) > 8:
                    raise _error(
                        "ROOM_NOT_INITIALIZED",
                        "The locked room roster is unavailable.",
                    )
                valuation_version, dataset_version = await self._active_valuation()
                eligibility = (
                    await self.db.scalars(
                        select(PokemonEligibility).where(
                            PokemonEligibility.dataset_version_id
                            == valuation_version.dataset_version_id,
                            PokemonEligibility.ruleset == valuation_version.ruleset,
                        )
                    )
                ).all()
                valuation_rows = (
                    await self.db.scalars(
                        select(PokemonValuation).where(
                            PokemonValuation.valuation_version_id == valuation_version.id,
                            PokemonValuation.dataset_version_id
                            == valuation_version.dataset_version_id,
                        )
                    )
                ).all()
                entries = build_auction_pool(
                    valuation_version,
                    eligibility,
                    valuation_rows,
                )
                ordered_entries = arrange_initial_pool(
                    entries,
                    await self._lot_profiles(valuation_version.dataset_version_id),
                )
                now = await self._database_now()
                mutation_started = True
                auction = AuctionSession(
                    id=uuid4(),
                    room_id=room.id,
                    valuation_version_id=valuation_version.id,
                    dataset_version_id=dataset_version.id,
                    creator_player_id=actor.id,
                    status="ready" if ordered_entries else "incomplete",
                    auction_revision=1,
                    last_action_sequence=0,
                    created_at=now,
                    completed_at=None if ordered_entries else now,
                    completion_reason=None if ordered_entries else "pool_exhausted",
                )
                self.db.add(auction)
                await self.db.flush()

                participants: dict[UUID, AuctionParticipant] = {}
                for player in players:
                    participant = AuctionParticipant(
                        auction_id=auction.id,
                        room_id=room.id,
                        player_id=player.id,
                        kind_snapshot=player.kind,
                        display_name_snapshot=player.display_name,
                        ai_strategy_snapshot=(
                            player.ai_strategy or "balanced" if player.kind == "ai" else None
                        ),
                        starting_credits=1000,
                        spent_credits=0,
                        roster_count=0,
                        participation_status=(
                            "departed" if player.presence == "left" else "eligible"
                        ),
                    )
                    self.db.add(participant)
                    participants[player.id] = participant
                await self.db.flush()

                for player_id in participants:
                    self.db.add(
                        AuctionCreditLedger(
                            id=uuid4(),
                            auction_id=auction.id,
                            player_id=player_id,
                            lot_id=None,
                            entry_type="grant",
                            amount=1000,
                            created_at=now,
                        )
                    )
                for order, entry in enumerate(ordered_entries, start=1):
                    self.db.add(self._pool_item(auction.id, order, entry))
                await self.db.flush()

                action = await self._record_action(
                    auction,
                    sequence=1,
                    action_type="created",
                    actor_player_id=actor.id,
                    details={"status": auction.status},
                )
                snapshot = await self._snapshot_locked(room, auction)
                body = snapshot.model_dump(mode="json")
                await self._complete_request(request, auction.id, 201, body, now)
                await self._queue_notification(room.id, auction, action.action_sequence, 1)
                return AuctionServiceResult(status_code=201, body=body)
            except AuctionServiceError as exc:
                if mutation_started:
                    raise
                return await self._stored_error(
                    request,
                    room,
                    await self._find_session(room.id),
                    exc,
                )
            except AuctionDomainError as exc:
                if mutation_started:
                    raise
                error = _domain_error(exc)
                return await self._stored_error(
                    request,
                    room,
                    await self._find_session(room.id),
                    error,
                )

    async def start_auction(
        self,
        room_code: str,
        reconnect_token: str,
        idempotency_key: UUID,
        expected_auction_revision: int,
    ) -> AuctionServiceResult:
        code = self._normalize_code(room_code)
        credential_hash = hash_secret(reconnect_token)
        async with self.db.begin():
            room = await self.rooms._lock_room_by_code(code)
            if room is None:
                raise _error("ROOM_NOT_FOUND", "Room not found.")
            if room.status == "closed":
                raise _error("ROOM_CLOSED", "Room is closed.")
            actor = await self._authenticate(room, credential_hash)
            body_data = {"expected_auction_revision": expected_auction_revision}
            request, replay = await self._begin_request(
                room,
                actor,
                "start",
                idempotency_key,
                _request_fingerprint("start", code, body_data),
            )
            if replay is not None:
                return replay
            auction: AuctionSession | None = None
            mutation_started = False
            try:
                await self._require_connected_host(room, actor)
                if room.status != "initialized":
                    raise _error(
                        "ROOM_NOT_INITIALIZED",
                        "The room must be initialized before starting an auction.",
                    )
                auction = await self._lock_session(room.id)
                if auction is None:
                    raise _error("AUCTION_NOT_FOUND", "Auction not found.")
                if auction.status != "ready":
                    if auction.status in {"completed", "incomplete", "awaiting_ai"}:
                        raise _error("AUCTION_TERMINAL", "The auction cannot be started.")
                    raise _error("AUCTION_NOT_READY", "The auction is not ready to start.")
                if expected_auction_revision != auction.auction_revision:
                    raise _error(
                        "AUCTION_REVISION_CONFLICT",
                        "Auction state changed; fetch the latest snapshot.",
                        current_auction_revision=auction.auction_revision,
                    )
                await self._lock_participants(auction.id)
                now = await self._database_now()
                if not await self._has_connected_human(auction.id, room.id):
                    raise _error(
                        "PLAYER_NOT_CONNECTED",
                        "At least one eligible human must be connected to start.",
                        current_auction_revision=auction.auction_revision,
                    )

                validate_auction_transition(auction.status, AuctionState.RUNNING)
                mutation_started = True
                await self._bump(
                    auction,
                    status="running",
                    revision=auction.auction_revision + 1,
                    started_at=now,
                )
                next_sequence = auction.last_action_sequence + 1
                started = await self._record_action(
                    auction,
                    sequence=next_sequence,
                    action_type="started",
                    actor_player_id=actor.id,
                    details={"status": "running"},
                )
                opened = await self._open_next_lot(auction, now)
                if opened is None:
                    await self._complete_incomplete(
                        auction,
                        now,
                        "pool_exhausted",
                        action_sequence=started.action_sequence + 1,
                    )
                    last_sequence = started.action_sequence + 1
                else:
                    lot_action = await self._record_action(
                        auction,
                        sequence=started.action_sequence + 1,
                        action_type="lot_opened",
                        lot_id=opened.id,
                        details=self._lot_opened_details(opened),
                    )
                    last_sequence = lot_action.action_sequence

                await self.db.refresh(auction)
                snapshot = await self._snapshot_locked(room, auction)
                body = snapshot.model_dump(mode="json")
                await self._complete_request(request, auction.id, 200, body, now)
                await self._queue_notification(
                    room.id,
                    auction,
                    started.action_sequence,
                    last_sequence,
                )
                return AuctionServiceResult(status_code=200, body=body)
            except AuctionServiceError as exc:
                if mutation_started:
                    raise
                return await self._stored_error(request, room, auction, exc)
            except AuctionDomainError as exc:
                if mutation_started:
                    raise
                return await self._stored_error(
                    request,
                    room,
                    auction,
                    _domain_error(exc),
                )

    async def get_snapshot(
        self,
        room_code: str,
        reconnect_token: str,
    ) -> AuctionSnapshotOut:
        code = self._normalize_code(room_code)
        credential_hash = hash_secret(reconnect_token)
        async with self.db.begin():
            room = await self.rooms._lock_room_by_code(code)
            if room is None:
                raise _error("ROOM_NOT_FOUND", "Room not found.")
            if room.status == "closed":
                raise _error("ROOM_CLOSED", "Room is closed.")
            await self._authenticate(room, credential_hash)
            auction = await self._find_session(room.id)
            if auction is None:
                raise _error("AUCTION_NOT_FOUND", "Auction not found.")
            await self._lock_session(room.id)
            return await self._snapshot_locked(room, auction)

    async def get_history(
        self,
        room_code: str,
        reconnect_token: str,
        *,
        after_sequence: int = 0,
        limit: int = 100,
    ) -> AuctionHistoryOut:
        code = self._normalize_code(room_code)
        credential_hash = hash_secret(reconnect_token)
        if after_sequence < 0 or not 1 <= limit <= 200:
            raise _error("INVALID_REQUEST", "History pagination parameters are invalid.")
        async with self.db.begin():
            room = await self.rooms._lock_room_by_code(code)
            if room is None:
                raise _error("ROOM_NOT_FOUND", "Room not found.")
            if room.status == "closed":
                raise _error("ROOM_CLOSED", "Room is closed.")
            await self._authenticate(room, credential_hash)
            auction = await self._lock_session(room.id)
            if auction is None:
                raise _error("AUCTION_NOT_FOUND", "Auction not found.")
            rows = (
                await self.db.scalars(
                    select(AuctionAction)
                    .where(
                        AuctionAction.auction_id == auction.id,
                        AuctionAction.action_sequence > after_sequence,
                    )
                    .order_by(AuctionAction.action_sequence)
                    .limit(limit + 1)
                )
            ).all()
            has_more = len(rows) > limit
            selected = rows[:limit]
            items = [
                AuctionHistoryItemOut(
                    event_id=row.event_id,
                    action_sequence=row.action_sequence,
                    auction_revision=row.auction_revision,
                    type=row.action_type,
                    created_at=row.created_at,
                    actor_player_id=row.actor_player_id,
                    lot_id=row.lot_id,
                    amount=row.amount,
                    details=row.details,
                )
                for row in selected
            ]
            return AuctionHistoryOut(
                auction_id=auction.id,
                auction_revision=auction.auction_revision,
                last_action_sequence=auction.last_action_sequence,
                items=items,
                next_after_sequence=(
                    selected[-1].action_sequence if has_more and selected else None
                ),
            )

    async def submit_bid(
        self,
        room_code: str,
        reconnect_token: str,
        idempotency_key: UUID,
        *,
        lot_id: UUID,
        amount: int,
        expected_auction_revision: int,
    ) -> AuctionServiceResult:
        return await self._bid_or_pass(
            room_code,
            reconnect_token,
            idempotency_key,
            operation="bid",
            payload={
                "lot_id": str(lot_id),
                "amount": amount,
                "expected_auction_revision": expected_auction_revision,
            },
            lot_id=lot_id,
            amount=amount,
            expected_auction_revision=expected_auction_revision,
        )

    async def pass_lot(
        self,
        room_code: str,
        reconnect_token: str,
        idempotency_key: UUID,
        *,
        lot_id: UUID,
        expected_auction_revision: int,
        full: bool = False,
    ) -> AuctionServiceResult:
        return await self._bid_or_pass(
            room_code,
            reconnect_token,
            idempotency_key,
            operation="pass",
            payload={
                "lot_id": str(lot_id),
                "expected_auction_revision": expected_auction_revision,
                **({"full": True} if full else {}),
            },
            lot_id=lot_id,
            amount=None,
            expected_auction_revision=expected_auction_revision,
        )

    async def settle_expired_lot(self, room_id: UUID) -> bool:
        """Settle an expired open lot under the normal room-first lock order."""
        async with self.db.begin():
            room = await self.db.scalar(
                select(Room)
                .where(Room.id == room_id)
                .with_for_update(skip_locked=True)
            )
            if room is None:
                return False
            auction = await self._lock_session(room.id)
            if auction is None:
                return False
            if room.status == "closed":
                if auction.status not in {"completed", "incomplete"}:
                    await self.sync_room_change_locked(room)
                    return True
                return False
            if auction.status != "running":
                return False
            if auction.execution_phase != "ai" and not await self._has_connected_human(
                auction.id, room.id
            ):
                await self.sync_room_change_locked(room)
                return True
            lot = await self._lock_open_lot(auction.id)
            if lot is None or lot.deadline_at is None:
                return False
            now = await self._database_now()
            if not is_deadline_expired(lot.deadline_at, now):
                return False

            participants = await self._lock_participants(auction.id)
            first_sequence, last_sequence = await self._settle_and_advance(
                room,
                auction,
                lot,
                participants,
                now,
                reason="deadline",
            )
            await self.db.refresh(auction)
            await self._queue_notification(
                room.id,
                auction,
                first_sequence,
                last_sequence,
            )
            return True

    async def _bid_or_pass(
        self,
        room_code: str,
        reconnect_token: str,
        idempotency_key: UUID,
        *,
        operation: str,
        payload: dict[str, Any],
        lot_id: UUID,
        amount: int | None,
        expected_auction_revision: int,
    ) -> AuctionServiceResult:
        code = self._normalize_code(room_code)
        credential_hash = hash_secret(reconnect_token)
        async with self.db.begin():
            room = await self.rooms._lock_room_by_code(code)
            if room is None:
                raise _error("ROOM_NOT_FOUND", "Room not found.")
            if room.status == "closed":
                raise _error("ROOM_CLOSED", "Room is closed.")
            actor = await self._authenticate(room, credential_hash)
            request, replay = await self._begin_request(
                room,
                actor,
                operation,
                idempotency_key,
                _request_fingerprint(operation, code, payload),
            )
            if replay is not None:
                return replay

            auction: AuctionSession | None = None
            mutation_started = False
            try:
                auction = await self._lock_session(room.id)
                if auction is None:
                    raise _error("AUCTION_NOT_FOUND", "Auction not found.")
                lot = await self._lock_open_lot(auction.id)
                if lot is None:
                    if auction.status in {"completed", "incomplete", "awaiting_ai"}:
                        raise _error(
                            "AUCTION_TERMINAL",
                            "The auction is not accepting participant actions.",
                            current_auction_revision=auction.auction_revision,
                        )
                    raise _error(
                        "AUCTION_NOT_RUNNING",
                        "There is no open lot accepting participant actions.",
                        current_auction_revision=auction.auction_revision,
                    )
                participants = await self._lock_participants(auction.id)
                participant = participants.get(actor.id)
                if participant is None:
                    raise _error("PLAYER_NOT_IN_ROOM", "Player is not an auction participant.")
                if participant.roster_count >= 10:
                    raise _error(
                        "ROSTER_FULL",
                        "A complete roster cannot bid or PASS on another lot.",
                    )
                room_player = await self.db.scalar(
                    select(RoomPlayer).where(
                        RoomPlayer.room_id == room.id,
                        RoomPlayer.id == actor.id,
                    )
                )
                if room_player is None or room_player.presence == "left":
                    raise _error("PLAYER_LEFT", "Player has left the room.")
                now = await self._database_now()

                if lot.id != lot_id:
                    raise _error(
                        "LOT_NOT_CURRENT",
                        "The request does not target the current lot.",
                        current_auction_revision=auction.auction_revision,
                        snapshot=await self._snapshot_locked(room, auction),
                    )
                if lot.deadline_at is not None and is_deadline_expired(lot.deadline_at, now):
                    mutation_started = True
                    first_sequence, last_sequence = await self._settle_and_advance(
                        room,
                        auction,
                        lot,
                        participants,
                        now,
                        reason="deadline",
                    )
                    await self.db.refresh(auction)
                    snapshot = await self._snapshot_locked(room, auction)
                    await self._queue_notification(
                        room.id,
                        auction,
                        first_sequence,
                        last_sequence,
                    )
                    raise _error(
                        "LOT_EXPIRED",
                        "The lot deadline has passed.",
                        current_auction_revision=auction.auction_revision,
                        snapshot=snapshot,
                    )

                if operation == "bid":
                    if amount is None:
                        raise _error("INVALID_BID_AMOUNT", "Bid amount is required.")
                    bid_sequence = await self._bid_sequence(lot.id)
                    passed_sequence = await self._latest_pass_sequence(
                        auction.id,
                        lot.id,
                        actor.id,
                    )
                    reservation = (
                        lot.current_high_bid
                        if lot.leader_player_id == actor.id
                        else 0
                    )
                    try:
                        validate_bid(
                            auction_state=auction.status,
                            lot_state=lot.state,
                            expected_auction_revision=expected_auction_revision,
                            current_auction_revision=auction.auction_revision,
                            lot_id=lot_id,
                            current_lot_id=lot.id,
                            player_id=actor.id,
                            leader_player_id=lot.leader_player_id,
                            amount=amount,
                            opening_bid=lot.opening_bid,
                            current_high_bid=lot.current_high_bid,
                            spent_credits=participant.spent_credits,
                            reserved_credits=reservation,
                            roster_count=participant.roster_count,
                            is_human=participant.kind_snapshot == "human",
                            is_connected=(
                                room_player.presence == "connected"
                                and await self.rooms._has_valid_active_session(
                                    room.id,
                                    actor.id,
                                )
                            ),
                            is_passed=is_player_passed(passed_sequence, bid_sequence),
                            deadline_at=lot.deadline_at,
                            database_now=now,
                        )
                    except AuctionDomainError as exc:
                        minimum = (
                            minimum_next_bid(lot.opening_bid, lot.current_high_bid)
                            if exc.code == "BID_TOO_LOW"
                            else None
                        )
                        raise _domain_error(exc, minimum_bid=minimum) from exc
                    mutation_started = True
                    action = await self._apply_bid(
                        auction, lot, actor.id, amount, bid_sequence, now
                    )
                    settled_last = await self._settle_if_uncontested(
                        room, auction, lot, participants, now
                    )
                    result = BidResponseOut(
                        accepted=True,
                        action=self._action_reference(action),
                        snapshot=await self._snapshot_locked(room, auction),
                    )
                    response_status = 201
                else:
                    bid_sequence = await self._bid_sequence(lot.id)
                    passed_sequence = await self._latest_pass_sequence(
                        auction.id,
                        lot.id,
                        actor.id,
                    )
                    validate_pass(
                        auction_state=auction.status,
                        lot_state=lot.state,
                        expected_auction_revision=expected_auction_revision,
                        current_auction_revision=auction.auction_revision,
                        lot_id=lot_id,
                        current_lot_id=lot.id,
                        player_id=actor.id,
                        leader_player_id=lot.leader_player_id,
                        is_human=participant.kind_snapshot == "human",
                        is_connected=(
                            room_player.presence == "connected"
                            and await self.rooms._has_valid_active_session(
                                room.id,
                                actor.id,
                            )
                        ),
                        is_already_passed=(
                            passed_sequence == FULL_PASS_SEQUENCE
                            if payload.get("full")
                            else is_player_passed(passed_sequence, bid_sequence)
                        ),
                        deadline_at=lot.deadline_at,
                        database_now=now,
                    )
                    record_pass(bid_sequence, lot.deadline_at)
                    mutation_started = True
                    action = await self._apply_pass(
                        auction,
                        lot,
                        actor.id,
                        FULL_PASS_SEQUENCE if payload.get("full") else bid_sequence,
                    )
                    settled_last = await self._settle_if_uncontested(
                        room, auction, lot, participants, now
                    )
                    result = PassResponseOut(
                        accepted=True,
                        action=self._action_reference(action),
                        snapshot=await self._snapshot_locked(room, auction),
                    )
                    response_status = 200

                await self.db.refresh(auction)
                result_body = result.model_dump(mode="json")
                now = await self._database_now()
                await self._complete_request(
                    request,
                    auction.id,
                    response_status,
                    result_body,
                    now,
                )
                await self._queue_notification(
                    room.id,
                    auction,
                    action.action_sequence,
                    settled_last or action.action_sequence,
                )
                return AuctionServiceResult(response_status, result_body)
            except AuctionServiceError as exc:
                if mutation_started and exc.code != "LOT_EXPIRED":
                    raise
                return await self._stored_error(request, room, auction, exc)
            except AuctionDomainError as exc:
                if mutation_started:
                    raise
                return await self._stored_error(
                    request,
                    room,
                    auction,
                    _domain_error(exc),
                )

    async def _apply_bid(
        self,
        auction: AuctionSession,
        lot: AuctionLot,
        player_id: UUID,
        amount: int,
        bid_sequence: int,
        now: datetime,
    ) -> AuctionAction:
        """Persist an already-validated bid. Shared by human and AI commands."""
        await self._bump(auction, revision=auction.auction_revision + 1)
        lot.deadline_at = lot_deadline(now)
        lot.current_high_bid = amount
        lot.leader_player_id = player_id
        await self.db.flush()
        action = await self._record_action(
            auction,
            sequence=auction.last_action_sequence + 1,
            action_type="bid_accepted",
            actor_player_id=player_id,
            lot_id=lot.id,
            amount=amount,
            details={
                "deadline_at": lot.deadline_at.astimezone(UTC)
                .isoformat()
                .replace("+00:00", "Z")
            },
        )
        self.db.add(
            AuctionBid(
                id=uuid4(),
                auction_id=auction.id,
                lot_id=lot.id,
                player_id=player_id,
                amount=amount,
                bid_sequence=bid_sequence + 1,
                action_id=action.event_id,
            )
        )
        await self.db.flush()
        return action

    async def _apply_pass(
        self,
        auction: AuctionSession,
        lot: AuctionLot,
        player_id: UUID,
        bid_sequence: int,
    ) -> AuctionAction:
        await self._bump(auction, revision=auction.auction_revision + 1)
        return await self._record_action(
            auction,
            sequence=auction.last_action_sequence + 1,
            action_type="pass_recorded",
            actor_player_id=player_id,
            lot_id=lot.id,
            details={"bid_sequence": bid_sequence},
        )

    async def begin_ai_phase(self, room_id: UUID) -> bool:
        """Hand an ``awaiting_ai`` auction to AI-only execution. Idempotent."""
        async with self.db.begin():
            room = await self.db.scalar(select(Room).where(Room.id == room_id).with_for_update())
            if room is None or room.status == "closed":
                return False
            auction = await self._lock_session(room.id)
            if auction is None or auction.status != "awaiting_ai":
                return False
            now = await self._database_now()
            first = auction.last_action_sequence + 1
            auction.execution_phase = "ai"
            await self._bump(auction, status="running", revision=auction.auction_revision + 1)
            await self._record_action(
                auction,
                sequence=first,
                action_type="status_changed",
                details={"status": "running", "execution_phase": "ai"},
            )
            opened = await self._open_next_lot(auction, now)
            if opened is None:
                await self._set_terminal(
                    auction,
                    now,
                    "incomplete",
                    "pool_exhausted",
                    sequence=first + 1,
                    increment_revision=False,
                )
            else:
                await self._record_action(
                    auction,
                    sequence=first + 1,
                    action_type="lot_opened",
                    lot_id=opened.id,
                    details=self._lot_opened_details(opened),
                )
            await self._queue_notification(room.id, auction, first, first + 1)
            return True

    async def execute_ai_decision(
        self,
        *,
        room_id: UUID,
        participant_id: UUID,
        lot_id: UUID,
        expected_auction_revision: int,
        strategy_id: str,
        strategy_version: str,
        action: str,
        amount: int | None,
        reason: str,
        summary: dict[str, Any],
    ) -> str:
        """Trusted internal command for AI seats. There is deliberately no HTTP route.

        The decision audit row and the bid/PASS commit in one transaction under the
        room lock, so a decision is applied exactly once and a crash leaves nothing
        half-done. Returns executed, no_action, stale, rejected or duplicate.
        """
        async with self.db.begin():
            room = await self.db.scalar(select(Room).where(Room.id == room_id).with_for_update())
            if room is None or room.status == "closed":
                return "stale"
            auction = await self._lock_session(room.id)
            if auction is None:
                return "stale"
            lot = await self._lock_open_lot(auction.id)
            participants = await self._lock_participants(auction.id)
            participant = participants.get(participant_id)
            if participant is None or participant.kind_snapshot != "ai":
                raise _error("UNAUTHORIZED_PLAYER", "Participant is not an AI seat.")
            if (
                lot is None
                or lot.id != lot_id
                or auction.status != "running"
                or auction.auction_revision != expected_auction_revision
            ):
                return "stale"
            if await self.db.scalar(
                select(AiDecision.id).where(
                    AiDecision.auction_id == auction.id,
                    AiDecision.participant_id == participant_id,
                    AiDecision.lot_id == lot_id,
                    AiDecision.input_auction_revision == expected_auction_revision,
                )
            ):
                return "duplicate"
            now = await self._database_now()
            if lot.deadline_at is None or is_deadline_expired(lot.deadline_at, now):
                return "stale"

            record = AiDecision(
                id=uuid4(),
                auction_id=auction.id,
                participant_id=participant_id,
                lot_id=lot_id,
                pokemon_id=lot.pokemon_id,
                input_auction_revision=expected_auction_revision,
                strategy_id=strategy_id,
                strategy_version=strategy_version,
                action=action,
                amount=amount,
                reason=reason[:64],
                summary=summary,
                state="no_action",
            )
            if action != "no_action":
                bid_sequence = await self._bid_sequence(lot.id)
                passed = await self._latest_pass_sequence(auction.id, lot.id, participant_id)
                seat = await self.db.scalar(
                    select(RoomPlayer).where(
                        RoomPlayer.room_id == room.id, RoomPlayer.id == participant_id
                    )
                )
                common = dict(
                    auction_state=auction.status,
                    lot_state=lot.state,
                    expected_auction_revision=expected_auction_revision,
                    current_auction_revision=auction.auction_revision,
                    lot_id=lot_id,
                    current_lot_id=lot.id,
                    player_id=participant_id,
                    leader_player_id=lot.leader_player_id,
                    is_human=False,
                    is_connected=False,
                    trusted_ai=True,
                    deadline_at=lot.deadline_at,
                    database_now=now,
                )
                try:
                    if participant.roster_count >= 10 or seat is None or seat.presence == "left":
                        raise AuctionDomainError("AI_INELIGIBLE", "AI seat cannot act.")
                    if action == "bid":
                        validate_bid(
                            **common,
                            amount=amount,
                            opening_bid=lot.opening_bid,
                            current_high_bid=lot.current_high_bid,
                            spent_credits=participant.spent_credits,
                            reserved_credits=0,
                            roster_count=participant.roster_count,
                            is_passed=is_player_passed(passed, bid_sequence),
                        )
                        applied = await self._apply_bid(
                            auction, lot, participant_id, amount, bid_sequence, now
                        )
                    else:
                        validate_pass(
                            **common, is_already_passed=is_player_passed(passed, bid_sequence)
                        )
                        applied = await self._apply_pass(
                            auction, lot, participant_id, bid_sequence
                        )
                except AuctionDomainError as exc:
                    record.state = "rejected"
                    record.result_code = exc.code
                else:
                    record.state = "executed"
                    record.action_event_id = applied.event_id
                    last = applied.action_sequence
                    last = (
                        await self._settle_if_uncontested(room, auction, lot, participants, now)
                        or last
                    )
                    await self._queue_notification(
                        room.id, auction, applied.action_sequence, last
                    )
            self.db.add(record)
            await self.db.flush()
            return record.state

    async def sync_room_change_locked(
        self,
        room: Room,
        *,
        changed_player_id: UUID | None = None,
        changed_player_ids: Sequence[UUID] | None = None,
    ) -> None:
        """Apply a Feature 4 presence/departure transition in its current transaction."""
        auction = await self._lock_session(room.id)
        if auction is None or auction.status in {"completed", "incomplete"}:
            return
        if auction.execution_phase == "ai" and room.status != "closed":
            return  # human presence does not govern the AI-only phase
        lot = await self._lock_open_lot(auction.id)
        participants = await self._lock_participants(auction.id)
        now = await self._database_now()
        first_sequence: int | None = None
        last_sequence: int | None = None
        leader_departed = False
        changed_ids = list(changed_player_ids or ())
        if changed_player_id is not None:
            changed_ids.append(changed_player_id)
        changed_ids = list(dict.fromkeys(changed_ids))
        if not changed_ids and room.status != "closed":
            connected_now = await self._has_connected_human(auction.id, room.id)
            if not (
                (auction.status == "awaiting_players" and connected_now)
                or (auction.status == "running" and not connected_now)
            ):
                return
        await self._bump(auction, revision=auction.auction_revision + 1)

        if room.status == "closed":
            if lot is not None:
                first_sequence, last_sequence = await self._close_lot(
                    auction,
                    lot,
                    now,
                    state="voided",
                    action_type="lot_voided",
                    reason="room_closed",
                    increment_revision=False,
                )
            terminal_sequence = (
                last_sequence + 1
                if last_sequence is not None
                else auction.last_action_sequence + 1
            )
            await self._set_terminal(
                auction,
                now,
                "incomplete",
                "room_closed",
                sequence=terminal_sequence,
                increment_revision=False,
            )
            last_sequence = terminal_sequence
        else:
            changed_players = (
                await self.db.scalars(
                    select(RoomPlayer).where(
                        RoomPlayer.room_id == room.id,
                        RoomPlayer.id.in_(changed_ids),
                    )
                )
            ).all() if changed_ids else []
            changed_by_id = {player.id: player for player in changed_players}
            leader = changed_by_id.get(lot.leader_player_id) if lot is not None else None
            if leader is not None and leader.presence == "left":
                leader_departed = True
                first_sequence, last_sequence = await self._close_lot(
                    auction,
                    lot,
                    now,
                    state="voided",
                    action_type="lot_voided",
                    reason="leader_departed",
                    increment_revision=False,
                )
            for player_id in changed_ids:
                player = changed_by_id.get(player_id)
                participant = participants.get(player_id)
                if player is None or participant is None:
                    continue
                first_sequence = first_sequence or auction.last_action_sequence + 1
                await self._record_participant_change(
                    auction,
                    player_id,
                    player.presence,
                    participant,
                    sequence=auction.last_action_sequence + 1,
                )
                last_sequence = auction.last_action_sequence

        connected = await self._has_connected_human(auction.id, room.id)
        eligible_humans = [
            item
            for item in participants.values()
            if item.kind_snapshot == "human"
            and item.participation_status != "departed"
        ]
        if room.status != "closed" and not eligible_humans:
            if lot is not None and lot.state == "open":
                first, last = await self._close_lot(
                    auction,
                    lot,
                    now,
                    state="voided",
                    action_type="lot_voided",
                    reason="no_eligible_humans",
                    increment_revision=False,
                )
                first_sequence = first_sequence or first
                last_sequence = last
            if auction.status not in {"incomplete", "completed"}:
                sequence = auction.last_action_sequence + 1
                await self._set_terminal(
                    auction,
                    now,
                    "incomplete",
                    "no_eligible_humans",
                    sequence=sequence,
                    increment_revision=False,
                )
                first_sequence = first_sequence or sequence
                last_sequence = sequence
        elif room.status != "closed" and leader_departed:
            sequence = auction.last_action_sequence + 1
            status_first, status_last = await self._advance_after_closed_lot(
                room,
                auction,
                participants,
                now,
                sequence=sequence,
                revision_already_bumped=True,
            )
            first_sequence = first_sequence or status_first
            last_sequence = status_last
        elif room.status != "closed" and auction.status == "running" and not connected:
            if lot is not None and lot.state == "open" and lot.deadline_at is not None:
                if is_deadline_expired(lot.deadline_at, now):
                    first, last = await self._settle_and_advance(
                        room,
                        auction,
                        lot,
                        participants,
                        now,
                        reason="deadline",
                        suspend_after=True,
                        revision_already_bumped=True,
                    )
                    first_sequence = first_sequence or first
                    last_sequence = last
                else:
                    lot.paused_remaining_ms = max(
                        0,
                        int((lot.deadline_at - now).total_seconds() * 1000),
                    )
                    lot.deadline_at = None
                    await self.db.flush()
            if auction.status == "running":
                sequence = auction.last_action_sequence + 1
                await self._bump(
                    auction,
                    status="awaiting_players",
                    revision=auction.auction_revision,
                )
                await self._record_action(
                    auction,
                    sequence=sequence,
                    action_type="status_changed",
                    details={"status": "awaiting_players"},
                )
                first_sequence = first_sequence or sequence
                last_sequence = sequence
        elif room.status != "closed" and auction.status == "awaiting_players" and connected:
            sequence = auction.last_action_sequence + 1
            await self._resume_after_presence(
                auction,
                now,
                sequence=sequence,
            )
            await self.db.refresh(auction)
            first_sequence = first_sequence or sequence
            last_sequence = auction.last_action_sequence
        elif (
            room.status != "closed"
            and auction.status in {"ready", "running", "awaiting_ai"}
            and first_sequence is None
            and changed_player_id is not None
        ):
            first_sequence = last_sequence = auction.last_action_sequence

        if room.status == "closed":
            first_sequence = first_sequence or 1
            last_sequence = last_sequence or first_sequence

        if first_sequence is not None and last_sequence is not None:
            await self.db.refresh(auction)
            await self._queue_notification(
                room.id,
                auction,
                first_sequence,
                last_sequence,
            )

    async def _resume_after_presence(
        self,
        auction: AuctionSession,
        now: datetime,
        *,
        sequence: int,
    ) -> None:
        lot = await self._lock_open_lot(auction.id)
        await self._bump(
            auction,
            status="running",
            revision=auction.auction_revision,
        )
        if lot is not None and lot.deadline_at is None:
            remaining = lot.paused_remaining_ms or 0
            lot.deadline_at = now + timedelta(milliseconds=remaining)
            lot.paused_remaining_ms = None
            await self.db.flush()
        elif lot is None:
            opened = await self._open_next_lot(auction, now)
            if opened is None:
                await self._set_terminal(
                    auction,
                    now,
                    "incomplete",
                    "pool_exhausted",
                    sequence=sequence,
                    increment_revision=False,
                )
                return
            await self._record_action(
                auction,
                sequence=sequence,
                action_type="status_changed",
                details={"status": "running"},
            )
            await self._record_action(
                auction,
                sequence=sequence + 1,
                action_type="lot_opened",
                lot_id=opened.id,
                details=self._lot_opened_details(opened),
            )
            return
        await self._record_action(
            auction,
            sequence=sequence,
            action_type="status_changed",
            details={"status": "running"},
        )

    async def _settle_if_uncontested(
        self,
        room: Room,
        auction: AuctionSession,
        lot: AuctionLot,
        participants: dict[UUID, AuctionParticipant],
        now: datetime,
    ) -> int | None:
        """Close the lot without waiting for the timer once nobody is left to bid.

        A seat is out if it is the leader, departed, full, unable to afford the next
        bid, or has passed since the latest bid. A disconnected player who could
        still bid keeps the timer running. Returns the last action sequence.
        """
        if len(participants) < 2:
            return None
        bid_sequence = await self._bid_sequence(lot.id)
        next_bid = minimum_next_bid(lot.opening_bid, lot.current_high_bid)
        for seat in participants.values():
            if (
                seat.player_id == lot.leader_player_id
                or seat.participation_status == "departed"
                or seat.roster_count >= 10
                or next_bid > maximum_bid(1000 - seat.spent_credits, seat.roster_count)
            ):
                continue
            passed = await self._latest_pass_sequence(auction.id, lot.id, seat.player_id)
            if not is_player_passed(passed, bid_sequence):
                return None
        _, last = await self._settle_and_advance(
            room, auction, lot, participants, now, reason="all_passed"
        )
        return last

    async def _settle_and_advance(
        self,
        room: Room,
        auction: AuctionSession,
        lot: AuctionLot,
        participants: dict[UUID, AuctionParticipant],
        now: datetime,
        *,
        reason: str,
        suspend_after: bool = False,
        revision_already_bumped: bool = False,
    ) -> tuple[int, int]:
        if not revision_already_bumped:
            await self._bump(auction, revision=auction.auction_revision + 1)
        if lot.leader_player_id is None:
            first, last = await self._close_lot(
                auction,
                lot,
                now,
                state="unsold",
                action_type="lot_unsold",
                reason=reason,
                increment_revision=False,
            )
        else:
            await self._award_lot(auction, lot, participants, now)
            first = last = auction.last_action_sequence + 1
            action = await self._record_action(
                auction,
                sequence=first,
                action_type="lot_awarded",
                lot_id=lot.id,
                actor_player_id=lot.leader_player_id,
                amount=lot.current_high_bid,
                details={
                    "pokemon_id": lot.pokemon_id,
                    "player_id": str(lot.leader_player_id),
                    "amount": lot.current_high_bid,
                },
            )
            last = action.action_sequence

        await self._refresh_participants(participants)
        await self.db.refresh(auction)
        if suspend_after:
            await self._bump(
                auction,
                status="awaiting_players",
                revision=auction.auction_revision,
            )
            action = await self._record_action(
                auction,
                sequence=last + 1,
                action_type="status_changed",
                details={"status": "awaiting_players"},
            )
            return first, action.action_sequence
        status_first, status_last = await self._advance_after_closed_lot(
            room,
            auction,
            participants,
            now,
            sequence=last + 1,
            revision_already_bumped=True,
        )
        return first, status_last if status_first is not None else last

    async def _advance_after_closed_lot(
        self,
        room: Room,
        auction: AuctionSession,
        participants: dict[UUID, AuctionParticipant],
        now: datetime,
        *,
        sequence: int,
        revision_already_bumped: bool = False,
    ) -> tuple[int | None, int]:
        await self.db.refresh(auction)
        eligible_humans = [
            item
            for item in participants.values()
            if item.kind_snapshot == "human"
            and item.participation_status != "departed"
        ]
        incomplete_humans = [item for item in eligible_humans if item.roster_count < 10]
        if not eligible_humans:
            await self._set_terminal(
                auction,
                now,
                "incomplete",
                "no_eligible_humans",
                sequence=sequence,
                increment_revision=not revision_already_bumped,
            )
            return sequence, sequence
        if auction.execution_phase != "ai" and not incomplete_humans:
            active_ai = [
                item
                for item in participants.values()
                if item.kind_snapshot == "ai"
                and item.participation_status != "departed"
                and item.roster_count < 10
            ]
            remaining = await self._has_available_pool_item(auction.id)
            if active_ai and remaining:
                await self._bump(
                    auction,
                    status="awaiting_ai",
                    revision=(
                        auction.auction_revision
                        if revision_already_bumped
                        else auction.auction_revision + 1
                    ),
                )
                await self._record_action(
                    auction,
                    sequence=sequence,
                    action_type="status_changed",
                    details={"status": "awaiting_ai"},
                )
                return sequence, sequence
            if active_ai and not remaining:
                reason = "pool_exhausted"
                status = "incomplete"
            else:
                reason = "rosters_complete"
                status = "completed"
            await self._set_terminal(
                auction,
                now,
                status,
                reason,
                sequence=sequence,
                increment_revision=not revision_already_bumped,
            )
            return sequence, sequence

        ai_phase = auction.execution_phase == "ai"
        if ai_phase and not any(
            item.kind_snapshot == "ai"
            and item.participation_status != "departed"
            and item.roster_count < 10
            for item in participants.values()
        ):
            await self._set_terminal(
                auction,
                now,
                "completed",
                "rosters_complete",
                sequence=sequence,
                increment_revision=not revision_already_bumped,
            )
            return sequence, sequence

        if not ai_phase and not await self._has_connected_human(auction.id, room.id):
            await self._bump(
                auction,
                status="awaiting_players",
                revision=(
                    auction.auction_revision
                    if revision_already_bumped
                    else auction.auction_revision + 1
                ),
            )
            await self._record_action(
                auction,
                sequence=sequence,
                action_type="status_changed",
                details={"status": "awaiting_players"},
            )
            return sequence, sequence

        opened = await self._open_next_lot(auction, now)
        if opened is None:
            await self._set_terminal(
                auction,
                now,
                "incomplete",
                "pool_exhausted",
                sequence=sequence,
                increment_revision=not revision_already_bumped,
            )
            return sequence, sequence
        await self._record_action(
            auction,
            sequence=sequence,
            action_type="lot_opened",
            lot_id=opened.id,
            details=self._lot_opened_details(opened),
        )
        return sequence, sequence

    async def _close_lot(
        self,
        auction: AuctionSession,
        lot: AuctionLot,
        now: datetime,
        *,
        state: str,
        action_type: str,
        reason: str,
        increment_revision: bool = True,
    ) -> tuple[int, int]:
        validate_lot_transition(lot.state, state)
        first = auction.last_action_sequence + 1
        if increment_revision:
            await self._bump(auction, revision=auction.auction_revision + 1)
        lot.state = state
        lot.deadline_at = None
        lot.paused_remaining_ms = None
        lot.closed_at = now
        await self.db.flush()
        action = await self._record_action(
            auction,
            sequence=first,
            action_type=action_type,
            lot_id=lot.id,
            details={
                "pokemon_id": lot.pokemon_id,
                "attempt_no": lot.attempt_no,
                "reason": reason,
            },
        )
        return first, action.action_sequence

    async def _award_lot(
        self,
        auction: AuctionSession,
        lot: AuctionLot,
        participants: dict[UUID, AuctionParticipant],
        now: datetime,
    ) -> None:
        if lot.leader_player_id is None or lot.current_high_bid is None:
            raise _error("AUCTION_OPERATION_FAILED", "The lot has no valid winning bid.")
        winner = participants[lot.leader_player_id]
        rosters = await self._rosters_by_participant(auction.id)
        validate_award(
            lot_state=lot.state,
            leader_player_id=lot.leader_player_id,
            winner_player_id=lot.leader_player_id,
            opening_bid=lot.opening_bid,
            current_high_bid=lot.current_high_bid,
            award_amount=lot.current_high_bid,
            spent_credits=winner.spent_credits,
            rosters=rosters,
            pokemon_id=lot.pokemon_id,
        )
        validate_roster_add(rosters.get(winner.player_id, ()), lot.pokemon_id)
        lot.state = "awarded"
        lot.winner_player_id = winner.player_id
        lot.deadline_at = None
        lot.paused_remaining_ms = None
        lot.closed_at = now
        await self.db.flush()
        self.db.add(
            AuctionCreditLedger(
                id=uuid4(),
                auction_id=auction.id,
                player_id=winner.player_id,
                lot_id=lot.id,
                entry_type="purchase",
                amount=-lot.current_high_bid,
                created_at=now,
            )
        )
        self.db.add(
            AuctionRoster(
                auction_id=auction.id,
                pokemon_id=lot.pokemon_id,
                room_id=auction.room_id,
                player_id=winner.player_id,
                lot_id=lot.id,
                amount=lot.current_high_bid,
                awarded_at=now,
            )
        )
        await self.db.flush()

    async def _open_next_lot(
        self,
        auction: AuctionSession,
        now: datetime,
    ) -> AuctionLot | None:
        item = await self._next_pool_item(auction.id)
        if item is None:
            return None
        attempt = next_lot_attempt(item.attempt_count)
        lot = AuctionLot(
            id=uuid4(),
            auction_id=auction.id,
            pokemon_id=item.pokemon_id,
            attempt_no=attempt,
            state="open",
            opening_bid=item.opening_bid,
            current_high_bid=None,
            leader_player_id=None,
            winner_player_id=None,
            opened_at=now,
            deadline_at=lot_deadline(now),
            paused_remaining_ms=None,
            closed_at=None,
        )
        self.db.add(lot)
        await self.db.flush()
        return lot

    async def _next_pool_item(self, auction_id: UUID) -> AuctionPoolItem | None:
        initial = (
            await self.db.scalars(
                select(AuctionPoolItem)
                .where(
                    AuctionPoolItem.auction_id == auction_id,
                    AuctionPoolItem.pool_state == "available",
                    AuctionPoolItem.attempt_count == 0,
                )
                .order_by(AuctionPoolItem.initial_queue_order)
                .limit(1)
                .with_for_update()
            )
        ).first()
        if initial is not None:
            return initial

        for retry_round, attempts in ((1, 1), (2, 2)):
            candidates = (
                await self.db.scalars(
                    select(AuctionPoolItem)
                    .where(
                        AuctionPoolItem.auction_id == auction_id,
                        AuctionPoolItem.pool_state == "available",
                        AuctionPoolItem.attempt_count == attempts,
                        (
                            AuctionPoolItem.retry_round.is_(None)
                            if retry_round == 1
                            else AuctionPoolItem.retry_round == 1
                        ),
                    )
                    .order_by(AuctionPoolItem.initial_queue_order)
                    .with_for_update()
                )
            ).all()
            if candidates:
                shuffled = list(candidates)
                from random import SystemRandom

                SystemRandom().shuffle(shuffled)
                for index, candidate in enumerate(shuffled, start=1):
                    candidate.retry_round = retry_round
                    candidate.retry_order = index
                await self.db.flush()
                return shuffled[0]

            in_round = (
                await self.db.scalars(
                    select(AuctionPoolItem)
                    .where(
                        AuctionPoolItem.auction_id == auction_id,
                        AuctionPoolItem.pool_state == "available",
                        AuctionPoolItem.retry_round == retry_round,
                        AuctionPoolItem.attempt_count == attempts,
                    )
                    .order_by(AuctionPoolItem.retry_order)
                    .limit(1)
                    .with_for_update()
                )
            ).first()
            if in_round is not None:
                return in_round
        return None

    async def _lot_profiles(self, dataset_version_id: int) -> dict[str, LotProfile]:
        rows = (
            await self.db.execute(
                select(
                    PokemonForm.id,
                    PokemonForm.species_id,
                    PokemonType.type_id,
                    PokemonForm.hp
                    + PokemonForm.attack
                    + PokemonForm.defense
                    + PokemonForm.sp_attack
                    + PokemonForm.sp_defense
                    + PokemonForm.speed,
                )
                .join(
                    PokemonType,
                    (PokemonType.dataset_version_id == PokemonForm.dataset_version_id)
                    & (PokemonType.pokemon_id == PokemonForm.id)
                    & (PokemonType.slot == 1),
                )
                .where(PokemonForm.dataset_version_id == dataset_version_id)
            )
        ).all()
        return {
            pokemon_id: LotProfile(species_id, type_id, stat_total)
            for pokemon_id, species_id, type_id, stat_total in rows
        }

    async def _active_valuation(self) -> tuple[ValuationVersion, DatasetVersion]:
        rows = (
            await self.db.execute(
                select(ValuationVersion, DatasetVersion)
                .join(
                    DatasetVersion,
                    DatasetVersion.id == ValuationVersion.dataset_version_id,
                )
                .where(
                    ValuationVersion.is_active.is_(True),
                    DatasetVersion.is_active.is_(True),
                    ValuationVersion.ruleset == AUCTION_RULESET,
                )
                .with_for_update(of=(ValuationVersion, DatasetVersion))
            )
        ).all()
        if len(rows) != 1:
            raise _error(
                "VALUATION_UNAVAILABLE",
                "No active valuation snapshot is available for auction creation.",
            )
        valuation, dataset = rows[0]
        return valuation, dataset

    async def _snapshot_locked(
        self,
        room: Room,
        auction: AuctionSession,
    ) -> AuctionSnapshotOut:
        participant_rows = (
            await self.db.execute(
                select(AuctionParticipant, RoomPlayer)
                .join(
                    RoomPlayer,
                    (RoomPlayer.room_id == AuctionParticipant.room_id)
                    & (RoomPlayer.id == AuctionParticipant.player_id),
                )
                .where(AuctionParticipant.auction_id == auction.id)
                .order_by(RoomPlayer.join_order)
            )
        ).all()
        open_lot = await self.db.scalar(
            select(AuctionLot).where(
                AuctionLot.auction_id == auction.id,
                AuctionLot.state == "open",
            )
        )
        roster_rows = (
            await self.db.execute(
                select(AuctionRoster, PokemonForm.display_name)
                .join(
                    PokemonForm,
                    (PokemonForm.dataset_version_id == auction.dataset_version_id)
                    & (PokemonForm.id == AuctionRoster.pokemon_id),
                )
                .where(AuctionRoster.auction_id == auction.id)
                .order_by(AuctionRoster.awarded_at, AuctionRoster.pokemon_id)
            )
        ).all()
        rosters: dict[UUID, list[RosterEntryOut]] = {}
        for roster, display_name in roster_rows:
            rosters.setdefault(roster.player_id, []).append(
                RosterEntryOut(
                    pokemon_id=roster.pokemon_id,
                    display_name=display_name,
                    lot_id=roster.lot_id,
                    amount=roster.amount,
                    awarded_at=roster.awarded_at,
                )
            )
        participants = []
        for participant, room_player in participant_rows:
            reserved = (
                open_lot.current_high_bid or 0
                if open_lot is not None and open_lot.leader_player_id == participant.player_id
                else 0
            )
            available = calculate_available_credits(participant.spent_credits, reserved)
            participants.append(
                AuctionParticipantOut(
                    player_id=participant.player_id,
                    kind=participant.kind_snapshot,
                    display_name=participant.display_name_snapshot,
                    presence=room_player.presence,
                    participation_status=participant.participation_status,
                    starting_credits=participant.starting_credits,
                    spent_credits=participant.spent_credits,
                    reserved_credits=reserved,
                    available_credits=available,
                    max_bid=maximum_bid(available, participant.roster_count),
                    roster_count=participant.roster_count,
                    roster=rosters.get(participant.player_id, []),
                    ai_strategy=participant.ai_strategy_snapshot,
                )
            )

        total, available_count, sold, exhausted, retry_round = await self._pool_summary(
            auction.id
        )
        current_lot = None
        if open_lot is not None:
            display_name = await self.db.scalar(
                select(PokemonForm.display_name).where(
                    PokemonForm.dataset_version_id == auction.dataset_version_id,
                    PokemonForm.id == open_lot.pokemon_id,
                )
            )
            accepted_count = await self.db.scalar(
                select(func.count()).select_from(AuctionBid).where(
                    AuctionBid.auction_id == auction.id,
                    AuctionBid.lot_id == open_lot.id,
                )
            )
            current_lot = CurrentLotOut(
                lot_id=open_lot.id,
                pokemon_id=open_lot.pokemon_id,
                display_name=display_name or open_lot.pokemon_id,
                attempt_no=open_lot.attempt_no,
                opening_bid=open_lot.opening_bid,
                current_high_bid=open_lot.current_high_bid,
                leader_player_id=open_lot.leader_player_id,
                minimum_next_bid=minimum_next_bid(
                    open_lot.opening_bid,
                    open_lot.current_high_bid,
                ),
                deadline_at=open_lot.deadline_at,
                paused_remaining_ms=open_lot.paused_remaining_ms,
                accepted_bid_count=accepted_count or 0,
            )
        server_time = await self._database_now()
        await self.db.refresh(auction)
        return AuctionSnapshotOut(
            auction_id=auction.id,
            room_id=room.id,
            room_code=room.code,
            status=auction.status,
            execution_phase=auction.execution_phase,
            auction_revision=auction.auction_revision,
            last_action_sequence=auction.last_action_sequence,
            valuation=ValuationSnapshotOut(
                dataset_version_id=auction.dataset_version_id,
                valuation_version_id=auction.valuation_version_id,
                ruleset=(
                    await self.db.scalar(
                        select(ValuationVersion.ruleset).where(
                            ValuationVersion.id == auction.valuation_version_id
                        )
                    )
                    or AUCTION_RULESET
                ),
                formula_version=(
                    await self.db.scalar(
                        select(ValuationVersion.formula_version).where(
                            ValuationVersion.id == auction.valuation_version_id
                        )
                    )
                    or ""
                ),
            ),
            server_time=server_time,
            created_at=auction.created_at,
            started_at=auction.started_at,
            completed_at=auction.completed_at,
            completion_reason=auction.completion_reason,
            participants=participants,
            current_lot=current_lot,
            pool_summary=PoolSummaryOut(
                total_count=total,
                available_count=available_count,
                sold_count=sold,
                exhausted_count=exhausted,
                retry_round=retry_round,
            ),
        )

    async def _pool_summary(self, auction_id: UUID) -> tuple[int, int, int, int, int]:
        rows = (
            await self.db.execute(
                select(AuctionPoolItem.pool_state, func.count())
                .where(AuctionPoolItem.auction_id == auction_id)
                .group_by(AuctionPoolItem.pool_state)
            )
        ).all()
        counts = {state: count for state, count in rows}
        retry_round = await self.db.scalar(
            select(func.coalesce(func.max(AuctionPoolItem.retry_round), 0)).where(
                AuctionPoolItem.auction_id == auction_id
            )
        )
        return (
            sum(counts.values()),
            counts.get("available", 0),
            counts.get("sold", 0),
            counts.get("exhausted", 0),
            retry_round or 0,
        )

    async def _begin_request(
        self,
        room: Room,
        actor: RoomPlayer,
        operation: str,
        key: UUID,
        fingerprint: bytes,
    ) -> tuple[AuctionRequest, AuctionServiceResult | None]:
        existing = await self.db.scalar(
            select(AuctionRequest)
            .where(
                AuctionRequest.room_id == room.id,
                AuctionRequest.player_id == actor.id,
                AuctionRequest.operation == operation,
                AuctionRequest.idempotency_key == key,
            )
            .with_for_update()
        )
        if existing is not None:
            if not hmac.compare_digest(existing.request_hash, fingerprint):
                raise _error(
                    "IDEMPOTENCY_KEY_REUSED",
                    "The idempotency key was already used for a different request.",
                )
            if (
                existing.response_status is None
                or existing.response_body is None
                or existing.completed_at is None
            ):
                raise _error(
                    "CONCURRENCY_CONFLICT",
                    "The request is still being processed; retry shortly.",
                )
            return existing, AuctionServiceResult(
                existing.response_status,
                existing.response_body,
            )
        request = AuctionRequest(
            id=uuid4(),
            room_id=room.id,
            player_id=actor.id,
            operation=operation,
            idempotency_key=key,
            request_hash=fingerprint,
        )
        self.db.add(request)
        await self.db.flush()
        return request, None

    async def _complete_request(
        self,
        request: AuctionRequest,
        auction_id: UUID | None,
        status_code: int,
        body: dict[str, Any],
        completed_at: datetime,
    ) -> None:
        request.auction_id = auction_id
        request.response_status = status_code
        request.response_body = body
        request.completed_at = completed_at
        await self.db.flush()

    async def _stored_error(
        self,
        request: AuctionRequest,
        room: Room,
        auction: AuctionSession | None,
        exc: AuctionServiceError,
    ) -> AuctionServiceResult:
        snapshot = exc.snapshot
        if snapshot is None and auction is not None and exc.code not in {
            "AUCTION_NOT_FOUND",
            "ROOM_NOT_FOUND",
            "UNAUTHORIZED_PLAYER",
        }:
            snapshot = await self._snapshot_locked(room, auction)
        error = AuctionErrorOut(
            code=exc.code,
            message=exc.message,
            current_auction_revision=(
                exc.current_auction_revision
                if exc.current_auction_revision is not None
                else auction.auction_revision if auction is not None else None
            ),
            minimum_next_bid=exc.minimum_next_bid,
            snapshot=snapshot,
        )
        body = error.to_body()
        await self._complete_request(
            request,
            auction.id if auction is not None else None,
            exc.status_code,
            body,
            await self._database_now(),
        )
        return AuctionServiceResult(exc.status_code, body)

    async def _lock_session(self, room_id: UUID) -> AuctionSession | None:
        return await self.db.scalar(
            select(AuctionSession)
            .where(AuctionSession.room_id == room_id)
            .with_for_update()
        )

    async def _find_session(self, room_id: UUID) -> AuctionSession | None:
        return await self.db.scalar(
            select(AuctionSession).where(AuctionSession.room_id == room_id)
        )

    async def _lock_open_lot(self, auction_id: UUID) -> AuctionLot | None:
        return await self.db.scalar(
            select(AuctionLot)
            .where(
                AuctionLot.auction_id == auction_id,
                AuctionLot.state == "open",
            )
            .with_for_update()
        )

    async def _lock_participants(
        self,
        auction_id: UUID,
    ) -> dict[UUID, AuctionParticipant]:
        rows = (
            await self.db.scalars(
                select(AuctionParticipant)
                .where(AuctionParticipant.auction_id == auction_id)
                .order_by(AuctionParticipant.player_id)
                .with_for_update()
            )
        ).all()
        return {row.player_id: row for row in rows}

    async def _authenticate(self, room: Room, credential_hash: bytes) -> RoomPlayer:
        actor = await self.rooms._authenticate_human_locked(room.id, credential_hash)
        if actor is None:
            raise _error("UNAUTHORIZED_PLAYER", "Invalid reconnect credential.")
        return actor

    async def _require_connected_host(self, room: Room, actor: RoomPlayer) -> None:
        if not actor.is_host or room.host_player_id != actor.id:
            raise _error("HOST_REQUIRED", "Current host permission required.")
        if (
            actor.presence != "connected"
            or not await self.rooms._has_valid_active_session(room.id, actor.id)
        ):
            raise _error("PLAYER_NOT_CONNECTED", "The host must be connected.")

    async def _has_connected_human(self, auction_id: UUID, room_id: UUID) -> bool:
        return bool(
            await self.db.scalar(
                select(
                    exists(
                        select(1)
                        .select_from(AuctionParticipant)
                        .join(
                            RoomPlayer,
                            (RoomPlayer.room_id == AuctionParticipant.room_id)
                            & (RoomPlayer.id == AuctionParticipant.player_id),
                        )
                        .join(
                            RoomPresenceSession,
                            (RoomPresenceSession.room_id == RoomPlayer.room_id)
                            & (RoomPresenceSession.player_id == RoomPlayer.id),
                        )
                        .where(
                            AuctionParticipant.auction_id == auction_id,
                            AuctionParticipant.room_id == room_id,
                            AuctionParticipant.kind_snapshot == "human",
                            AuctionParticipant.participation_status != "departed",
                            RoomPlayer.presence == "connected",
                            RoomPresenceSession.disconnected_at.is_(None),
                            RoomPresenceSession.lease_expires_at > func.clock_timestamp(),
                        )
                    )
                )
            )
        )

    async def _latest_pass_sequence(
        self,
        auction_id: UUID,
        lot_id: UUID,
        player_id: UUID,
    ) -> int | None:
        details = await self.db.scalar(
            select(AuctionAction.details)
            .where(
                AuctionAction.auction_id == auction_id,
                AuctionAction.lot_id == lot_id,
                AuctionAction.actor_player_id == player_id,
                AuctionAction.action_type == "pass_recorded",
            )
            .order_by(AuctionAction.action_sequence.desc())
            .limit(1)
        )
        value = details.get("bid_sequence") if details else None
        return value if isinstance(value, int) else None

    async def _bid_sequence(self, lot_id: UUID) -> int:
        return (
            await self.db.scalar(
                select(func.coalesce(func.max(AuctionBid.bid_sequence), 0)).where(
                    AuctionBid.lot_id == lot_id
                )
            )
            or 0
        )

    async def _rosters_by_participant(
        self,
        auction_id: UUID,
    ) -> dict[UUID, list[str]]:
        rows = (
            await self.db.execute(
                select(AuctionRoster.player_id, AuctionRoster.pokemon_id).where(
                    AuctionRoster.auction_id == auction_id
                )
            )
        ).all()
        rosters: dict[UUID, list[str]] = {}
        for player_id, pokemon_id in rows:
            rosters.setdefault(player_id, []).append(pokemon_id)
        return rosters

    async def _record_action(
        self,
        auction: AuctionSession,
        *,
        sequence: int,
        action_type: str,
        actor_player_id: UUID | None = None,
        lot_id: UUID | None = None,
        amount: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> AuctionAction:
        action = AuctionAction(
            event_id=uuid4(),
            auction_id=auction.id,
            action_sequence=sequence,
            auction_revision=auction.auction_revision,
            action_type=action_type,
            actor_player_id=actor_player_id,
            lot_id=lot_id,
            amount=amount,
            details=details or {},
        )
        self.db.add(action)
        await self.db.flush()
        await self.db.refresh(auction, attribute_names=["last_action_sequence"])
        return action

    async def _refresh_participants(
        self,
        participants: dict[UUID, AuctionParticipant],
    ) -> None:
        for participant in participants.values():
            await self.db.refresh(participant)

    async def _record_participant_change(
        self,
        auction: AuctionSession,
        player_id: UUID,
        presence: str,
        participant: AuctionParticipant | None,
        *,
        sequence: int,
    ) -> bool:
        if participant is None:
            return False
        action = await self._record_action(
            auction,
            sequence=sequence,
            action_type="participant_changed",
            actor_player_id=player_id,
            details={
                "player_id": str(player_id),
                "presence": presence,
                "participation_status": participant.participation_status,
            },
        )
        return action is not None

    async def _bump(
        self,
        auction: AuctionSession,
        *,
        revision: int,
        status: str | None = None,
        started_at: datetime | None = None,
    ) -> None:
        if status is not None:
            validate_auction_transition(auction.status, status)
            auction.status = status
        auction.auction_revision = revision
        if started_at is not None:
            auction.started_at = started_at
        await self.db.flush()

    async def _set_terminal(
        self,
        auction: AuctionSession,
        now: datetime,
        status: str,
        reason: str,
        *,
        sequence: int,
        increment_revision: bool = True,
    ) -> None:
        validate_auction_transition(auction.status, status)
        if increment_revision:
            auction.auction_revision += 1
        auction.status = status
        auction.completed_at = now
        auction.completion_reason = reason
        await self.db.flush()
        await self._record_action(
            auction,
            sequence=sequence,
            action_type="status_changed",
            details={"status": status, "completion_reason": reason},
        )

    async def _complete_incomplete(
        self,
        auction: AuctionSession,
        now: datetime,
        reason: str,
        *,
        action_sequence: int,
    ) -> None:
        await self._set_terminal(
            auction,
            now,
            "incomplete",
            reason,
            sequence=action_sequence,
            increment_revision=False,
        )

    async def _has_available_pool_item(self, auction_id: UUID) -> bool:
        return bool(
            await self.db.scalar(
                select(
                    exists(
                        select(1).where(
                            AuctionPoolItem.auction_id == auction_id,
                            AuctionPoolItem.pool_state == "available",
                        )
                    )
                )
            )
        )

    async def _database_now(self) -> datetime:
        value = await self.db.scalar(text("SELECT clock_timestamp()"))
        if value is None:
            raise _error("DATABASE_ERROR", "Could not read PostgreSQL time.")
        return value

    async def _queue_notification(
        self,
        room_id: UUID,
        auction: AuctionSession,
        first_sequence: int,
        last_sequence: int,
    ) -> None:
        payload = json.dumps(
            {
                "room_id": str(room_id),
                "auction_id": str(auction.id),
                "auction_revision": auction.auction_revision,
                "first_action_sequence": first_sequence,
                "last_action_sequence": last_sequence,
                "namespace": "auction",
            },
            separators=(",", ":"),
        )
        await self.db.execute(
            text("SELECT pg_notify(:channel, :payload)"),
            {"channel": AUCTION_NOTIFICATION_CHANNEL, "payload": payload},
        )

    @staticmethod
    def _normalize_code(room_code: str) -> str:
        try:
            return normalize_room_code(room_code)
        except RoomDomainError as exc:
            raise _error("INVALID_ROOM_CODE", "Room code is invalid.") from exc

    @staticmethod
    def _pool_item(
        auction_id: UUID,
        order: int,
        entry: AuctionPoolEntry,
    ) -> AuctionPoolItem:
        return AuctionPoolItem(
            auction_id=auction_id,
            valuation_version_id=entry.valuation_version_id,
            pokemon_id=entry.pokemon_id,
            source_status=entry.valuation_status.value,
            source_base_bid=entry.source_base_bid,
            opening_bid=entry.opening_bid,
            initial_queue_order=order,
            retry_round=None,
            retry_order=None,
            attempt_count=0,
            pool_state="available",
        )

    @staticmethod
    def _action_reference(action: AuctionAction) -> dict[str, Any]:
        return {
            "event_id": action.event_id,
            "action_sequence": action.action_sequence,
            "auction_revision": action.auction_revision,
        }

    @staticmethod
    def _lot_opened_details(lot: AuctionLot) -> dict[str, Any]:
        return {
            "lot_id": str(lot.id),
            "pokemon_id": lot.pokemon_id,
            "attempt_no": lot.attempt_no,
            "opening_bid": lot.opening_bid,
            "deadline_at": (
                lot.deadline_at.astimezone(UTC).isoformat().replace("+00:00", "Z")
                if lot.deadline_at
                else None
            ),
        }


async def apply_room_auction_transition(
    db: AsyncSession,
    room: Room,
    *,
    changed_player_id: UUID | None = None,
    changed_player_ids: Sequence[UUID] | None = None,
) -> None:
    """Bridge a committed-in-transaction Feature 4 room mutation to its auction."""
    await AuctionService(db).sync_room_change_locked(
        room,
        changed_player_id=changed_player_id,
        changed_player_ids=changed_player_ids,
    )
