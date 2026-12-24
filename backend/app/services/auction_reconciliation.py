import asyncio
import logging
import time
from collections import Counter, defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.domain.auction import AuctionDomainError
from app.models.auction import (
    AuctionCreditLedger,
    AuctionLot,
    AuctionParticipant,
    AuctionPoolItem,
    AuctionRoster,
    AuctionSession,
)
from app.models.room import Room
from app.services.auction import AuctionService, AuctionServiceError
from app.services.room import RoomServiceError

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class AuctionInvariantIssue:
    auction_id: UUID
    code: str
    lot_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class LotAuditRow:
    id: UUID
    state: str
    pokemon_id: str
    winner_player_id: UUID | None
    current_high_bid: int | None
    deadline_at_present: bool
    paused_remaining_ms: int | None


@dataclass(frozen=True, slots=True)
class RosterAuditRow:
    lot_id: UUID
    pokemon_id: str
    player_id: UUID
    amount: int


@dataclass(frozen=True, slots=True)
class LedgerAuditRow:
    lot_id: UUID | None
    player_id: UUID
    entry_type: str
    amount: int


@dataclass(frozen=True, slots=True)
class ParticipantAuditRow:
    player_id: UUID
    starting_credits: int
    spent_credits: int
    roster_count: int


def audit_auction_state(
    *,
    auction_id: UUID,
    status: str,
    room_status: str,
    lots: list[LotAuditRow],
    rosters: list[RosterAuditRow],
    ledger: list[LedgerAuditRow],
    participants: list[ParticipantAuditRow],
    pool_attempt_counts: list[int],
) -> list[AuctionInvariantIssue]:
    """Return invariant violations without changing persisted auction state."""
    issues: list[AuctionInvariantIssue] = []

    def report(code: str, lot_id: UUID | None = None) -> None:
        issues.append(AuctionInvariantIssue(auction_id, code, lot_id))

    open_lots = [lot for lot in lots if lot.state == "open"]
    if len(open_lots) > 1:
        report("multiple_open_lots", open_lots[1].id)
    if room_status == "closed" and status in {
        "ready",
        "running",
        "awaiting_players",
        "awaiting_ai",
    }:
        report("active_auction_in_closed_room")
    if status == "running":
        if len(open_lots) != 1:
            report("running_without_exactly_one_open_lot")
        elif not open_lots[0].deadline_at_present:
            report("running_open_lot_without_deadline", open_lots[0].id)
    elif status in {"ready", "awaiting_ai", "completed", "incomplete"} and open_lots:
        report("nonrunning_auction_has_open_lot", open_lots[0].id)
    elif status == "awaiting_players":
        for lot in open_lots:
            if lot.deadline_at_present or lot.paused_remaining_ms is None:
                report("invalid_suspended_lot_deadline", lot.id)

    rosters_by_lot: dict[UUID, list[RosterAuditRow]] = defaultdict(list)
    owners_by_pokemon: dict[str, set[UUID]] = defaultdict(set)
    pokemon_roster_counts: Counter[str] = Counter()
    rosters_by_pokemon: dict[str, list[RosterAuditRow]] = defaultdict(list)
    roster_counts: Counter[UUID] = Counter()
    for roster in rosters:
        rosters_by_lot[roster.lot_id].append(roster)
        owners_by_pokemon[roster.pokemon_id].add(roster.player_id)
        pokemon_roster_counts[roster.pokemon_id] += 1
        rosters_by_pokemon[roster.pokemon_id].append(roster)
        roster_counts[roster.player_id] += 1
    lots_by_id = {lot.id: lot for lot in lots}

    for lot in lots:
        lot_rosters = rosters_by_lot.get(lot.id, [])
        if lot.state == "awarded":
            if len(lot_rosters) != 1:
                report("awarded_lot_roster_count_mismatch", lot.id)
            elif (
                lot_rosters[0].pokemon_id != lot.pokemon_id
                or lot_rosters[0].player_id != lot.winner_player_id
                or lot_rosters[0].amount != lot.current_high_bid
            ):
                report("awarded_lot_roster_mismatch", lot.id)
        elif lot_rosters:
            report("roster_references_nonawarded_lot", lot.id)
    for roster in rosters:
        if roster.lot_id not in lots_by_id:
            report("roster_references_missing_lot", roster.lot_id)

    for pokemon_id, owners in owners_by_pokemon.items():
        if len(owners) > 1:
            report(
                "pokemon_owned_by_multiple_participants",
                rosters_by_pokemon[pokemon_id][0].lot_id,
            )
    if any(count > 1 for count in pokemon_roster_counts.values()):
        pokemon_id = next(
            pokemon_id
            for pokemon_id, count in pokemon_roster_counts.items()
            if count > 1
        )
        report(
            "duplicate_pokemon_roster_entry",
            rosters_by_pokemon[pokemon_id][0].lot_id,
        )

    purchases_by_lot: dict[UUID, list[LedgerAuditRow]] = defaultdict(list)
    spending_by_player: Counter[UUID] = Counter()
    grants_by_player: Counter[UUID] = Counter()
    for entry in ledger:
        if entry.entry_type == "purchase":
            spending_by_player[entry.player_id] += -entry.amount
            if entry.lot_id is None:
                report("purchase_debit_without_lot")
            else:
                purchases_by_lot[entry.lot_id].append(entry)
        elif entry.entry_type == "grant":
            grants_by_player[entry.player_id] += entry.amount
            if entry.amount != 1000 or entry.lot_id is not None:
                report("invalid_starting_credit_grant")

    for lot in lots:
        purchases = purchases_by_lot.get(lot.id, [])
        if lot.state == "awarded":
            if len(purchases) != 1:
                report("awarded_lot_purchase_count_mismatch", lot.id)
            elif (
                purchases[0].player_id != lot.winner_player_id
                or -purchases[0].amount != lot.current_high_bid
            ):
                report("awarded_lot_purchase_mismatch", lot.id)
        elif purchases:
            report("purchase_references_nonawarded_lot", lot.id)

    for lot_id in purchases_by_lot:
        if lot_id not in lots_by_id:
            report("purchase_references_missing_lot", lot_id)

    for participant in participants:
        if participant.starting_credits != 1000:
            report("invalid_participant_starting_credits")
        if (
            participant.spent_credits < 0
            or participant.spent_credits > participant.starting_credits
        ):
            report("participant_spending_out_of_bounds")
        if participant.spent_credits != spending_by_player[participant.player_id]:
            report("participant_spending_ledger_mismatch")
        if grants_by_player[participant.player_id] != 1000:
            report("participant_grant_ledger_mismatch")
        actual_roster_count = roster_counts[participant.player_id]
        if participant.roster_count > 10 or actual_roster_count > 10:
            report("participant_roster_limit_exceeded")
        if participant.roster_count != actual_roster_count:
            report("participant_roster_count_mismatch")

    if any(attempt_count < 0 or attempt_count > 3 for attempt_count in pool_attempt_counts):
        report("pool_attempt_count_out_of_bounds")

    return issues


def is_retryable_database_error(error: SQLAlchemyError) -> bool:
    if not isinstance(error, DBAPIError):
        return False
    if error.connection_invalidated:
        return True

    original = error.orig
    visited: set[int] = set()
    while original is not None and id(original) not in visited:
        visited.add(id(original))
        sqlstate = getattr(original, "sqlstate", None) or getattr(
            original,
            "pgcode",
            None,
        )
        if sqlstate in {"40001", "40P01", "55P03", "57P01"}:
            return True
        if isinstance(sqlstate, str) and sqlstate.startswith("08"):
            return True
        original = getattr(original, "__cause__", None)
    return False


async def retry_database_operation[T](
    operation: Callable[[], Awaitable[T]],
    *,
    attempts: int | None = None,
    backoff_seconds: float | None = None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> T:
    """Retry only transient database errors after each operation has rolled back."""
    max_attempts = (
        settings.auction_worker_retry_attempts if attempts is None else attempts
    )
    base_delay = (
        settings.auction_worker_retry_backoff_seconds
        if backoff_seconds is None
        else backoff_seconds
    )
    for attempt in range(max_attempts):
        try:
            return await operation()
        except SQLAlchemyError as exc:
            if attempt + 1 >= max_attempts or not is_retryable_database_error(exc):
                raise
            await sleep(min(base_delay * (2**attempt), 5.0))
    raise RuntimeError("Database retry loop exited unexpectedly.")


async def find_due_room_ids(
    db: AsyncSession,
    *,
    limit: int,
) -> list[UUID]:
    result = await db.scalars(
        select(Room.id)
        .join(AuctionSession, AuctionSession.room_id == Room.id)
        .join(AuctionLot, AuctionLot.auction_id == AuctionSession.id)
        .where(
            AuctionSession.status == "running",
            AuctionLot.state == "open",
            AuctionLot.deadline_at.is_not(None),
            AuctionLot.deadline_at <= func.clock_timestamp(),
        )
        .order_by(AuctionLot.deadline_at, Room.id)
        .limit(limit)
    )
    return list(result.all())


async def _settle_expired_room(
    room_id: UUID,
    session_factory: async_sessionmaker[AsyncSession],
) -> bool:
    async with session_factory() as db:
        return await AuctionService(db).settle_expired_lot(room_id)


async def process_due_lots_once(
    session_factory: async_sessionmaker[AsyncSession] = AsyncSessionLocal,
    *,
    batch_size: int | None = None,
) -> int:
    """Settle one bounded batch; each lot is rechecked under its room lock."""
    async with session_factory() as db:
        async with db.begin():
            room_ids = await find_due_room_ids(
                db,
                limit=(
                    settings.auction_worker_batch_size
                    if batch_size is None
                    else batch_size
                ),
            )

    settled = 0
    for room_id in room_ids:
        try:
            did_settle = await retry_database_operation(
                lambda room_id=room_id: _settle_expired_room(room_id, session_factory)
            )
        except SQLAlchemyError as exc:
            logger.warning(
                "Auction deadline processing failed room_id=%s (%s)",
                room_id,
                type(exc).__name__,
            )
            continue
        except AuctionServiceError as exc:
            logger.error(
                "Auction deadline transition rejected room_id=%s code=%s",
                room_id,
                exc.code,
            )
            continue
        except AuctionDomainError as exc:
            logger.error(
                "Auction deadline domain invariant failed room_id=%s code=%s",
                room_id,
                exc.code,
            )
            continue
        except RoomServiceError as exc:
            logger.error(
                "Auction deadline room transition failed room_id=%s code=%s",
                room_id,
                exc.code,
            )
            continue
        except Exception as exc:
            logger.exception(
                "Unexpected auction deadline failure room_id=%s (%s)",
                room_id,
                type(exc).__name__,
            )
            continue
        settled += int(did_settle)
    return settled


async def _audit_one_auction(
    session_factory: async_sessionmaker[AsyncSession],
    auction_id: UUID,
    room_id: UUID,
) -> list[AuctionInvariantIssue]:
    async with session_factory() as db:
        async with db.begin():
            room = await db.scalar(
                select(Room)
                .where(Room.id == room_id)
                .with_for_update(skip_locked=True)
            )
            if room is None:
                return []
            auction = await db.scalar(
                select(AuctionSession)
                .where(
                    AuctionSession.id == auction_id,
                    AuctionSession.room_id == room_id,
                )
                .with_for_update()
            )
            if auction is None:
                return []
            lots = (
                await db.scalars(
                    select(AuctionLot).where(AuctionLot.auction_id == auction_id)
                )
            ).all()
            rosters = (
                await db.scalars(
                    select(AuctionRoster).where(
                        AuctionRoster.auction_id == auction_id
                    )
                )
            ).all()
            ledger = (
                await db.scalars(
                    select(AuctionCreditLedger).where(
                        AuctionCreditLedger.auction_id == auction_id
                    )
                )
            ).all()
            participants = (
                await db.scalars(
                    select(AuctionParticipant).where(
                        AuctionParticipant.auction_id == auction_id
                    )
                )
            ).all()
            pool_attempt_counts = (
                await db.scalars(
                    select(AuctionPoolItem.attempt_count).where(
                        AuctionPoolItem.auction_id == auction_id
                    )
                )
            ).all()

            return audit_auction_state(
                auction_id=auction_id,
                status=auction.status,
                room_status=room.status,
                lots=[
                    LotAuditRow(
                        id=lot.id,
                        state=lot.state,
                        pokemon_id=lot.pokemon_id,
                        winner_player_id=lot.winner_player_id,
                        current_high_bid=lot.current_high_bid,
                        deadline_at_present=lot.deadline_at is not None,
                        paused_remaining_ms=lot.paused_remaining_ms,
                    )
                    for lot in lots
                ],
                rosters=[
                    RosterAuditRow(
                        lot_id=roster.lot_id,
                        pokemon_id=roster.pokemon_id,
                        player_id=roster.player_id,
                        amount=roster.amount,
                    )
                    for roster in rosters
                ],
                ledger=[
                    LedgerAuditRow(
                        lot_id=entry.lot_id,
                        player_id=entry.player_id,
                        entry_type=entry.entry_type,
                        amount=entry.amount,
                    )
                    for entry in ledger
                ],
                participants=[
                    ParticipantAuditRow(
                        player_id=participant.player_id,
                        starting_credits=participant.starting_credits,
                        spent_credits=participant.spent_credits,
                        roster_count=participant.roster_count,
                    )
                    for participant in participants
                ],
                pool_attempt_counts=list(pool_attempt_counts),
            )


async def reconcile_auction_invariants(
    session_factory: async_sessionmaker[AsyncSession] = AsyncSessionLocal,
) -> list[AuctionInvariantIssue]:
    """Inspect persisted auctions and report violations without repairing them."""
    async with session_factory() as db:
        references = (
            await db.execute(
                select(AuctionSession.id, AuctionSession.room_id).order_by(
                    AuctionSession.created_at
                )
            )
        ).all()

    issues: list[AuctionInvariantIssue] = []
    for auction_id, room_id in references:
        try:
            issues.extend(await retry_database_operation(
                lambda auction_id=auction_id, room_id=room_id: _audit_one_auction(
                    session_factory,
                    auction_id,
                    room_id,
                )
            ))
        except Exception as exc:
            logger.exception(
                "Auction invariant audit failed auction_id=%s room_id=%s (%s)",
                auction_id,
                room_id,
                type(exc).__name__,
            )
    return issues


async def reconcile_auction_state_once(
    session_factory: async_sessionmaker[AsyncSession] = AsyncSessionLocal,
    *,
    batch_size: int | None = None,
    include_audit: bool = True,
) -> tuple[int, list[AuctionInvariantIssue]]:
    settled = await process_due_lots_once(
        session_factory,
        batch_size=batch_size,
    )
    issues = (
        await reconcile_auction_invariants(session_factory)
        if include_audit
        else []
    )
    for issue in issues:
        logger.error(
            "Auction invariant violation code=%s auction_id=%s lot_id=%s",
            issue.code,
            issue.auction_id,
            issue.lot_id,
        )
    return settled, issues


async def run_auction_reconciliation(stop_event: asyncio.Event) -> None:
    """Continuously recover expired lots and periodically audit persisted state."""
    last_audit: float | None = None
    while not stop_event.is_set():
        now = time.monotonic()
        include_audit = (
            last_audit is None
            or now - last_audit >= settings.auction_audit_interval_seconds
        )
        try:
            await retry_database_operation(
                lambda include_audit=include_audit: reconcile_auction_state_once(
                    include_audit=include_audit
                )
            )
            if include_audit:
                last_audit = time.monotonic()
        except Exception as exc:
            logger.warning(
                "Auction reconciliation operation failed (%s)",
                type(exc).__name__,
            )

        try:
            await asyncio.wait_for(
                stop_event.wait(),
                timeout=settings.auction_worker_interval_seconds,
            )
        except TimeoutError:
            continue
