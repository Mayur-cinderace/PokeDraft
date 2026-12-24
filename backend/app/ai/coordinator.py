"""AI orchestration: find work in PostgreSQL, build context, decide, execute.

Polling persisted state is what makes this restart-safe: there is no in-memory queue.
At most one AI action is applied per auction per tick, which staggers bidders, and the
order rotates per lot so that no seat has a permanent first-mover advantage.
Evaluation runs outside any row lock; AuctionService revalidates before writing.
"""

import asyncio
import hashlib
import logging
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai.evaluation import Evaluation, PokemonFacts, TypeChart, evaluate
from app.ai.strategies import (
    STRATEGY_VERSION,
    Decision,
    DecisionContext,
    get_strategy,
    summary,
)
from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.domain.auction import is_player_passed
from app.models.auction import (
    AiDecision,
    AuctionAction,
    AuctionBid,
    AuctionLot,
    AuctionParticipant,
    AuctionPoolItem,
    AuctionRoster,
    AuctionSession,
)
from app.models.pokemon_data import PokemonForm, PokemonType, TypeMatchup
from app.models.room import Room
from app.services.auction import AuctionService

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class DatasetFacts:
    pokemon: dict[str, PokemonFacts]
    chart: TypeChart


# Dataset versions are immutable, so their facts are loaded once per process.
_facts_cache: dict[tuple[str, int], DatasetFacts] = {}


async def load_dataset_facts(db: AsyncSession, version_id: int) -> DatasetFacts:
    key = (str(db.get_bind().url), version_id)
    if key in _facts_cache:
        return _facts_cache[key]
    forms = (
        await db.execute(
            select(
                PokemonForm.id,
                PokemonForm.hp,
                PokemonForm.attack,
                PokemonForm.defense,
                PokemonForm.sp_attack,
                PokemonForm.sp_defense,
                PokemonForm.speed,
            ).where(PokemonForm.dataset_version_id == version_id)
        )
    ).all()
    types: dict[str, list[str]] = {}
    for pokemon_id, type_id in (
        await db.execute(
            select(PokemonType.pokemon_id, PokemonType.type_id)
            .where(PokemonType.dataset_version_id == version_id)
            .order_by(PokemonType.pokemon_id, PokemonType.slot)
        )
    ).all():
        types.setdefault(pokemon_id, []).append(type_id)
    multipliers = {
        (row.attacking_type_id, row.defending_type_id): float(row.damage_multiplier)
        for row in await db.scalars(
            select(TypeMatchup).where(TypeMatchup.dataset_version_id == version_id)
        )
    }
    totals = sorted(sum(row[1:]) for row in forms)
    rank = {total: index / max(1, len(totals) - 1) for index, total in enumerate(totals)}
    facts = DatasetFacts(
        pokemon={
            row[0]: PokemonFacts(
                row[0], tuple(types.get(row[0], ())), tuple(row[1:]), rank[sum(row[1:])]
            )
            for row in forms
        },
        chart=TypeChart(multipliers, tuple(sorted({a for a, _ in multipliers}))),
    )
    _facts_cache[key] = facts
    return facts


@dataclass(frozen=True, slots=True)
class PendingDecision:
    room_id: UUID
    participant_id: UUID
    lot_id: UUID
    revision: int
    strategy_id: str
    context: DecisionContext | None
    decision: Decision


def _rotation_key(lot_id: UUID, player_id: UUID) -> bytes:
    return hashlib.sha256(lot_id.bytes + player_id.bytes).digest()


async def plan_next_decision(db: AsyncSession, auction_id: UUID) -> PendingDecision | None:
    """Return the next AI seat's proposal for the open lot, or None if all are settled."""
    auction = await db.get(AuctionSession, auction_id, populate_existing=True)
    if auction is None or auction.status != "running":
        return None
    lot = await db.scalar(
        select(AuctionLot).where(AuctionLot.auction_id == auction_id, AuctionLot.state == "open")
    )
    if lot is None or lot.deadline_at is None:
        return None
    if lot.deadline_at <= await db.scalar(select(func.clock_timestamp())):
        return None
    participants = (
        await db.scalars(
            select(AuctionParticipant).where(AuctionParticipant.auction_id == auction_id)
        )
    ).all()
    bid_sequence = (
        await db.scalar(
            select(func.max(AuctionBid.bid_sequence)).where(AuctionBid.lot_id == lot.id)
        )
        or 0
    )
    passes: dict[UUID, int] = {}
    for actor, details in (
        await db.execute(
            select(AuctionAction.actor_player_id, AuctionAction.details).where(
                AuctionAction.auction_id == auction_id,
                AuctionAction.lot_id == lot.id,
                AuctionAction.action_type == "pass_recorded",
            )
        )
    ).all():
        passes[actor] = max(passes.get(actor, 0), details.get("bid_sequence", 0))
    decided = set(
        await db.scalars(
            select(AiDecision.participant_id).where(
                AiDecision.auction_id == auction_id,
                AiDecision.lot_id == lot.id,
                AiDecision.input_auction_revision == auction.auction_revision,
            )
        )
    )
    eligible = [
        p
        for p in participants
        if p.kind_snapshot == "ai"
        and p.participation_status == "eligible"
        and p.roster_count < 10
        and p.player_id != lot.leader_player_id
        and p.player_id not in decided
        and not is_player_passed(passes.get(p.player_id), bid_sequence)
    ]
    if not eligible:
        return None
    seat = min(eligible, key=lambda p: _rotation_key(lot.id, p.player_id))

    def pending(context, decision):
        return PendingDecision(
            auction.room_id,
            seat.player_id,
            lot.id,
            auction.auction_revision,
            seat.ai_strategy_snapshot or "balanced",
            context,
            decision,
        )

    try:
        strategy = get_strategy(seat.ai_strategy_snapshot)
        facts = await load_dataset_facts(db, auction.dataset_version_id)
        roster_ids = (
            await db.scalars(
                select(AuctionRoster.pokemon_id).where(
                    AuctionRoster.auction_id == auction_id,
                    AuctionRoster.player_id == seat.player_id,
                )
            )
        ).all()
        # Sorted by price, so nothing about the hidden queue order is visible.
        cheapest = (
            await db.scalars(
                select(AuctionPoolItem.opening_bid)
                .where(
                    AuctionPoolItem.auction_id == auction_id,
                    AuctionPoolItem.pool_state == "available",
                    AuctionPoolItem.pokemon_id != lot.pokemon_id,
                )
                .order_by(AuctionPoolItem.opening_bid)
            )
        ).all()
        rivals = [
            p
            for p in participants
            if p.player_id != seat.player_id and p.participation_status == "eligible"
        ]
        evaluation: Evaluation = evaluate(
            facts.pokemon.get(lot.pokemon_id),
            [facts.pokemon[i] for i in roster_ids if i in facts.pokemon],
            facts.chart,
            await db.scalar(
                select(AuctionPoolItem.source_base_bid).where(
                    AuctionPoolItem.auction_id == auction_id,
                    AuctionPoolItem.pokemon_id == lot.pokemon_id,
                )
            )
            or lot.opening_bid,
        )
        context = DecisionContext(
            evaluation=evaluation,
            opening_bid=lot.opening_bid,
            current_high_bid=lot.current_high_bid,
            # The seat is never the leader here, so it has no live reservation.
            available_credits=1000 - seat.spent_credits,
            roster_count=seat.roster_count,
            cheapest_remaining=tuple(cheapest),
            attempt_no=lot.attempt_no,
            rival_roster_counts=tuple(p.roster_count for p in rivals),
            rival_available=tuple(1000 - p.spent_credits for p in rivals),
            ai_phase=auction.execution_phase == "ai",
        )
        return pending(context, strategy.decide(context))
    except (ValueError, KeyError, ArithmeticError) as exc:
        logger.error(
            "AI evaluation failed auction_id=%s participant_id=%s lot_id=%s (%s)",
            auction_id,
            seat.player_id,
            lot.id,
            type(exc).__name__,
        )
        # Recorded as a no-op so one bad seat cannot starve the others.
        return pending(None, Decision("no_action", None, "evaluation_failed"))


async def run_auction_step(
    auction_id: UUID, session_factory: async_sessionmaker[AsyncSession]
) -> str | None:
    """Apply at most one AI decision (or the AI-phase hand-off) for one auction."""
    async with session_factory() as db:
        async with db.begin():
            row = (
                await db.execute(
                    select(AuctionSession.status, AuctionSession.room_id).where(
                        AuctionSession.id == auction_id
                    )
                )
            ).first()
        if row is None:
            return None
        if row.status == "awaiting_ai":
            return "handoff" if await AuctionService(db).begin_ai_phase(row.room_id) else None
        async with db.begin():
            pending = await plan_next_decision(db, auction_id)
        if pending is None:
            return None
        decision = pending.decision
        outcome = await AuctionService(db).execute_ai_decision(
            room_id=pending.room_id,
            participant_id=pending.participant_id,
            lot_id=pending.lot_id,
            expected_auction_revision=pending.revision,
            strategy_id=pending.strategy_id,
            strategy_version=STRATEGY_VERSION,
            action=decision.action,
            amount=decision.amount,
            reason=decision.reason,
            summary=summary(pending.context, decision) if pending.context else {},
        )
        logger.info(
            "AI decision auction_id=%s participant_id=%s lot_id=%s action=%s outcome=%s",
            auction_id,
            pending.participant_id,
            pending.lot_id,
            decision.action,
            outcome,
        )
        return outcome


async def process_ai_once(
    session_factory: async_sessionmaker[AsyncSession] = AsyncSessionLocal,
) -> int:
    """One pass over every auction with AI work. A failure never stops the others."""
    async with session_factory() as db:
        auction_ids = (
            await db.scalars(
                select(AuctionSession.id)
                .join(Room, Room.id == AuctionSession.room_id)
                .where(
                    Room.status != "closed",
                    AuctionSession.status.in_(("running", "awaiting_ai")),
                    select(AuctionParticipant.player_id)
                    .where(
                        AuctionParticipant.auction_id == AuctionSession.id,
                        AuctionParticipant.kind_snapshot == "ai",
                        AuctionParticipant.roster_count < 10,
                    )
                    .exists(),
                )
            )
        ).all()

    async def step(auction_id: UUID) -> bool:
        try:
            async with asyncio.timeout(settings.ai_decision_timeout_seconds):
                return await run_auction_step(auction_id, session_factory) is not None
        except Exception as exc:  # the AI subsystem must never take the auction down
            logger.warning("AI step failed auction_id=%s (%s)", auction_id, type(exc).__name__)
            return False

    return sum([await step(auction_id) for auction_id in auction_ids])


async def run_ai_coordinator(stop_event: asyncio.Event) -> None:
    while not stop_event.is_set():
        try:
            await process_ai_once()
        except Exception as exc:
            logger.warning("AI coordinator pass failed (%s)", type(exc).__name__)
        try:
            await asyncio.wait_for(stop_event.wait(), settings.ai_worker_interval_seconds)
        except TimeoutError:
            continue
