import asyncio
import time
from collections import Counter
from uuid import UUID, uuid4

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

import app.ai.coordinator as coordinator
from app.models.auction import (
    AiDecision,
    AuctionBid,
    AuctionParticipant,
    AuctionRoster,
    AuctionSession,
)
from app.services.auction import AuctionService
from app.services.auction_reconciliation import (
    process_due_lots_once,
    reconcile_auction_invariants,
)
from app.services.room import RoomService
from tests.integration.conftest import get_verified_test_database_url
from tests.integration.test_auction_api_integration import (
    connect_room_player,
    prepare_auction_database,
)

STRATEGIES = ("conservative", "aggressive", "balanced", "adaptive")


async def setup(session, strategies=STRATEGIES):
    await prepare_auction_database(session)
    rooms = RoomService(session)
    host = await rooms.create_room("Human")
    code, token = host.room.code, host.reconnect_token
    for player in host.room.players:
        if player.kind == "ai":
            await rooms.remove_ai_player(code, token, player.player_id)
    await connect_room_player(rooms, code, host.room.room_id, token)
    for name in strategies:
        await rooms.add_ai_player(code, token, f"{name[:12]} AI", name)
    await rooms.initialize_room(code, token)
    service = AuctionService(session)
    ready = (await service.create_auction(code, token, uuid4())).body
    started = await service.start_auction(code, token, uuid4(), ready["auction_revision"])
    assert started.status_code == 200
    await session.rollback()
    return code, token, host.room.room_id, started.body


def factory():
    engine = create_async_engine(get_verified_test_database_url(), poolclass=NullPool)
    return engine, async_sessionmaker(engine, expire_on_commit=False)


async def expire_open_lot(sessions, human_online=True):
    async with sessions() as db, db.begin():
        await db.execute(
            text(
                "UPDATE auction_lots SET deadline_at = clock_timestamp() - interval '1 second' "
                "WHERE state = 'open'"
            )
        )
        # Stand in for the browser heartbeat on the human's presence lease.
        await db.execute(
            text(
                "UPDATE room_presence_sessions SET lease_expires_at = "
                "clock_timestamp() + make_interval(secs => :lease) WHERE disconnected_at IS NULL"
            ),
            {"lease": 30 if human_online else -1},
        )
    await process_due_lots_once(sessions)


async def drain(auction_id, sessions, timings=None):
    outcomes = []
    for _ in range(300):
        started = time.perf_counter()
        outcome = await coordinator.run_auction_step(auction_id, sessions)
        if outcome is None:
            return outcomes
        if timings is not None:
            timings.append(time.perf_counter() - started)
        outcomes.append(outcome)
    raise AssertionError("AI bidding did not terminate")


async def test_human_and_ai_auction_runs_to_completion(test_db_session):
    code, token, room_id, snapshot = await setup(test_db_session)
    auction_id = snapshot["auction_id"]
    host_id = next(p["player_id"] for p in snapshot["participants"] if p["kind"] == "human")
    engine, sessions = factory()
    timings, phases = [], set()
    service = AuctionService(test_db_session)
    try:
        for _ in range(400):
            await test_db_session.rollback()
            current = await service.get_snapshot(code, token)
            await test_db_session.rollback()
            phases.add((current.status, current.execution_phase))
            if current.status in {"completed", "incomplete"}:
                break
            await drain(auction_id, sessions, timings)
            current = await service.get_snapshot(code, token)
            await test_db_session.rollback()
            human = next(p for p in current.participants if p.kind == "human")
            lot = current.current_lot
            if (
                current.execution_phase == "human"
                and lot is not None
                and human.roster_count < 10
                and str(lot.leader_player_id) != host_id
            ):
                reserve = 10 * (9 - human.roster_count)
                amount = lot.minimum_next_bid
                if amount <= min(95, human.available_credits - reserve):
                    await service.submit_bid(
                        code,
                        token,
                        uuid4(),
                        lot_id=lot.lot_id,
                        amount=amount,
                        expected_auction_revision=current.auction_revision,
                    )
                    await test_db_session.rollback()
                    await drain(auction_id, sessions, timings)
            await expire_open_lot(sessions, current.execution_phase == "human")

        await test_db_session.rollback()
        final = await service.get_snapshot(code, token)
        await test_db_session.rollback()
        assert final.status == "completed", (final.status, final.completion_reason)
        assert final.execution_phase == "ai"
        assert ("running", "ai") in phases
        assert all(p.roster_count == 10 and p.spent_credits <= 1000 for p in final.participants)
        owned = (await test_db_session.scalars(select(AuctionRoster.pokemon_id))).all()
        assert len(owned) == len(set(owned)) == 50
        assert await reconcile_auction_invariants(sessions) == []
        states = Counter(await test_db_session.scalars(select(AiDecision.state)))
        assert states["executed"] > 0 and states["rejected"] == 0
        ordered = sorted(timings)
        print(
            f"\nsteps={len(ordered)} p50={ordered[len(ordered) // 2] * 1000:.1f}ms "
            f"p95={ordered[int(len(ordered) * 0.95)] * 1000:.1f}ms "
            f"max={ordered[-1] * 1000:.1f}ms states={dict(states)}"
        )
        for p in final.participants:
            prices = [r.amount for r in p.roster]
            print(p.display_name, "spent", p.spent_credits, "max", max(prices))
    finally:
        await engine.dispose()


async def test_automatically_created_ai_seat_bids_through_feature_six(
    test_db_session,
) -> None:
    await prepare_auction_database(test_db_session)
    rooms = RoomService(test_db_session)
    host = await rooms.create_room("Human")
    code, token = host.room.code, host.reconnect_token
    ai_ids = {player.player_id for player in host.room.players if player.kind == "ai"}
    assert len(ai_ids) == 7

    await connect_room_player(rooms, code, host.room.room_id, token)
    await rooms.initialize_room(code, token)
    auctions = AuctionService(test_db_session)
    created = await auctions.create_auction(code, token, uuid4())
    assert created.status_code == 201
    started = await auctions.start_auction(
        code,
        token,
        uuid4(),
        created.body["auction_revision"],
    )
    assert started.status_code == 200
    assert len(started.body["participants"]) == 8
    assert sum(p["kind"] == "ai" for p in started.body["participants"]) == 7

    await test_db_session.rollback()
    engine, sessions = factory()
    try:
        assert await coordinator.process_ai_once(sessions) == 1
        async with sessions() as db:
            decision = await db.scalar(select(AiDecision))
        assert decision is not None
        assert decision.participant_id in ai_ids
        assert decision.state == "executed"
    finally:
        await engine.dispose()


async def test_concurrent_workers_never_duplicate_an_action(test_db_session):
    *_, snapshot = await setup(test_db_session)
    engine, sessions = factory()
    try:
        for _ in range(12):
            await asyncio.gather(
                *(coordinator.run_auction_step(snapshot["auction_id"], sessions) for _ in range(4))
            )
        bids = (
            await test_db_session.execute(
                select(AuctionBid.lot_id, AuctionBid.amount).order_by(AuctionBid.bid_sequence)
            )
        ).all()
        assert bids and len(bids) == len(set(bids))
        inputs = (
            await test_db_session.execute(
                select(AiDecision.participant_id, AiDecision.input_auction_revision)
            )
        ).all()
        assert len(inputs) == len(set(inputs))
    finally:
        await engine.dispose()


async def test_evaluation_failure_is_isolated_and_humans_can_still_bid(
    test_db_session, monkeypatch
):
    code, token, _, snapshot = await setup(test_db_session, ("balanced",))
    engine, sessions = factory()

    def broken(*_args):
        raise ValueError("boom")

    monkeypatch.setattr(coordinator, "evaluate", broken)
    try:
        assert await coordinator.process_ai_once(sessions) == 1
        assert await coordinator.process_ai_once(sessions) == 0  # no retry storm
        record = await test_db_session.scalar(select(AiDecision))
        assert (record.action, record.reason) == ("no_action", "evaluation_failed")
        await test_db_session.rollback()
        result = await AuctionService(test_db_session).submit_bid(
            code,
            token,
            uuid4(),
            lot_id=UUID(snapshot["current_lot"]["lot_id"]),
            amount=snapshot["current_lot"]["minimum_next_bid"],
            expected_auction_revision=snapshot["auction_revision"],
        )
        assert result.status_code == 201
    finally:
        await engine.dispose()


async def test_stale_and_human_targeted_commands_are_refused(test_db_session):
    _, _, room_id, snapshot = await setup(test_db_session, ("balanced",))
    by_kind = {p["kind"]: UUID(p["player_id"]) for p in snapshot["participants"]}
    service = AuctionService(test_db_session)
    command = dict(
        room_id=room_id,
        lot_id=UUID(snapshot["current_lot"]["lot_id"]),
        strategy_id="balanced",
        strategy_version="1",
        action="bid",
        amount=snapshot["current_lot"]["minimum_next_bid"],
        reason="test",
        summary={},
    )
    stale = await service.execute_ai_decision(
        participant_id=by_kind["ai"], expected_auction_revision=0, **command
    )
    assert stale == "stale"
    try:
        await service.execute_ai_decision(
            participant_id=by_kind["human"],
            expected_auction_revision=snapshot["auction_revision"],
            **command,
        )
        raise AssertionError("human seat accepted an AI command")
    except Exception as exc:
        assert getattr(exc, "code", None) == "UNAUTHORIZED_PLAYER"
    await test_db_session.rollback()
    assert await test_db_session.scalar(select(func.count()).select_from(AiDecision)) == 0
    assert await test_db_session.scalar(select(AuctionSession.execution_phase)) == "human"
    strategies = set(
        await test_db_session.scalars(select(AuctionParticipant.ai_strategy_snapshot))
    )
    assert strategies == {None, "balanced"}
