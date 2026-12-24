import asyncio
import json
import subprocess
import sys
from collections.abc import AsyncGenerator
from typing import Any
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

import app.services.auction_reconciliation as auction_reconciliation
import app.services.room_notifications as room_notifications
from app.core.config import BACKEND_DIR, ROOT_DIR
from app.core.database import get_db
from app.main import app
from app.models.auction import (
    AuctionAction,
    AuctionCreditLedger,
    AuctionLot,
    AuctionRoster,
    AuctionSession,
)
from app.models.room import RoomPresenceSession
from app.services.auction import AuctionService
from app.services.auction_reconciliation import (
    process_due_lots_once,
    reconcile_auction_invariants,
)
from app.services.ingestion import ingest_dataset
from app.services.room import RoomMutationResult, RoomService
from app.services.room_notifications import RoomConnectionHub, RoomNotificationListener
from app.services.valuation import create_valuation_snapshot
from tests.integration.conftest import get_verified_test_database_url


async def prepare_auction_database(session: AsyncSession) -> None:
    test_url = get_verified_test_database_url()
    migration = subprocess.run(
        [
            sys.executable,
            "-m",
            "alembic",
            "-x",
            f"db_url={test_url}",
            "upgrade",
            "head",
        ],
        cwd=BACKEND_DIR,
        capture_output=True,
        text=True,
        check=False,
    )
    assert migration.returncode == 0, f"Alembic failed: {migration.stderr}"
    await session.execute(text("TRUNCATE rooms CASCADE"))
    await session.execute(text("TRUNCATE api_rate_limits"))
    await session.commit()
    await ingest_dataset(session, ROOT_DIR / "data" / "source" / "pokemon-data")
    await create_valuation_snapshot(session, ruleset="champions-md")


def install_database_override(session: AsyncSession) -> None:
    async def override() -> AsyncGenerator[AsyncSession, None]:
        yield session

    app.dependency_overrides[get_db] = override


async def connect_room_player(
    service: RoomService,
    room_code: str,
    room_id,
    token: str,
) -> UUID:
    connection_session_id = uuid4()
    issued = await service.issue_websocket_ticket(
        room_code,
        token,
        connection_session_id,
    )
    await service.consume_websocket_ticket(
        room_id,
        issued.ticket,
        connection_session_id,
    )
    return connection_session_id


async def remove_auto_ai_seats(
    service: RoomService,
    room: RoomMutationResult,
) -> None:
    assert room.reconnect_token is not None
    for player in room.room.players:
        if player.kind == "ai":
            await service.remove_ai_player(
                room.room.code,
                room.reconnect_token,
                player.player_id,
            )


async def create_running_auction(
    session: AsyncSession,
) -> tuple[RoomService, RoomMutationResult, dict[str, Any]]:
    rooms = RoomService(session)
    created = await rooms.create_room("Timer Host")
    await remove_auto_ai_seats(rooms, created)
    await connect_room_player(
        rooms,
        created.room.code,
        created.room.room_id,
        created.reconnect_token,
    )
    await rooms.initialize_room(created.room.code, created.reconnect_token)

    auctions = AuctionService(session)
    created_auction = await auctions.create_auction(
        created.room.code,
        created.reconnect_token,
        uuid4(),
    )
    assert created_auction.status_code == 201
    ready = created_auction.body
    started = await auctions.start_auction(
        created.room.code,
        created.reconnect_token,
        uuid4(),
        ready["auction_revision"],
    )
    assert started.status_code == 200
    return rooms, created, started.body


class EventSocket:
    def __init__(self, fail_on_send: bool = False) -> None:
        self.events: list[dict[str, Any]] = []
        self.closed = False
        self.fail_on_send = fail_on_send

    async def send_json(self, event: dict[str, Any]) -> None:
        if self.fail_on_send:
            raise RuntimeError("simulated disconnected socket")
        self.events.append(event)

    async def close(self, code: int = 1000, reason: str | None = None) -> None:
        self.closed = True


@pytest.mark.asyncio
async def test_auction_api_lifecycle_pass_replay_and_expired_settlement(
    client: AsyncClient,
    test_db_session: AsyncSession,
) -> None:
    await prepare_auction_database(test_db_session)
    install_database_override(test_db_session)
    try:
        rooms = RoomService(test_db_session)
        created = await rooms.create_room("Host")
        await remove_auto_ai_seats(rooms, created)
        joined = await rooms.join_room(created.room.code, "Guest")
        host_session_id = await connect_room_player(
            rooms,
            created.room.code,
            created.room.room_id,
            created.reconnect_token,
        )
        guest_session_id = await connect_room_player(
            rooms,
            created.room.code,
            created.room.room_id,
            joined.reconnect_token,
        )
        await rooms.initialize_room(created.room.code, created.reconnect_token)

        host_headers = {
            "Authorization": f"Bearer {created.reconnect_token}",
            "Idempotency-Key": str(uuid4()),
        }
        create_response = await client.post(
            f"/api/rooms/{created.room.code}/auction",
            headers=host_headers,
            json={},
        )
        assert create_response.status_code == 201, create_response.text
        initial = create_response.json()
        assert initial["status"] == "ready"
        assert initial["valuation"]["ruleset"] == "champions-md"
        assert len(initial["participants"]) == 2
        assert all(player["starting_credits"] == 1000 for player in initial["participants"])

        start_key = str(uuid4())
        start_response = await client.post(
            f"/api/rooms/{created.room.code}/auction/start",
            headers={
                "Authorization": f"Bearer {created.reconnect_token}",
                "Idempotency-Key": start_key,
            },
            json={"expected_auction_revision": initial["auction_revision"]},
        )
        assert start_response.status_code == 200, start_response.text
        running = start_response.json()
        lot = running["current_lot"]
        assert running["status"] == "running"
        assert lot is not None

        session_factory = async_sessionmaker(
            bind=test_db_session.bind,
            expire_on_commit=False,
        )

        async def submit_opening_bid(token: str):
            async with session_factory() as session:
                return await AuctionService(session).submit_bid(
                    created.room.code,
                    token,
                    uuid4(),
                    lot_id=UUID(lot["lot_id"]),
                    amount=lot["opening_bid"],
                    expected_auction_revision=running["auction_revision"],
                )

        simultaneous = await asyncio.gather(
            submit_opening_bid(created.reconnect_token),
            submit_opening_bid(joined.reconnect_token),
        )
        accepted = [result for result in simultaneous if result.status_code == 201]
        rejected = [result for result in simultaneous if result.status_code == 409]
        assert len(accepted) == len(rejected) == 1
        assert rejected[0].body["code"] == "AUCTION_REVISION_CONFLICT"
        leading_token = (
            created.reconnect_token
            if simultaneous[0].status_code == 201
            else joined.reconnect_token
        )
        challenger_token = (
            joined.reconnect_token
            if leading_token == created.reconnect_token
            else created.reconnect_token
        )
        current_snapshot = accepted[0].body["snapshot"]

        challenger_key = str(uuid4())
        challenger_payload = {
            "lot_id": lot["lot_id"],
            "amount": lot["opening_bid"] + 5,
            "expected_auction_revision": current_snapshot["auction_revision"],
        }
        challenger_bid = await client.post(
            f"/api/rooms/{created.room.code}/auction/bids",
            headers={
                "Authorization": f"Bearer {challenger_token}",
                "Idempotency-Key": challenger_key,
            },
            json=challenger_payload,
        )
        assert challenger_bid.status_code == 201, challenger_bid.text
        challenger_deadline = challenger_bid.json()["snapshot"]["current_lot"][
            "deadline_at"
        ]
        assert challenger_deadline > current_snapshot["current_lot"]["deadline_at"]
        replayed_bid = await client.post(
            f"/api/rooms/{created.room.code}/auction/bids",
            headers={
                "Authorization": f"Bearer {challenger_token}",
                "Idempotency-Key": challenger_key,
            },
            json=challenger_payload,
        )
        assert replayed_bid.json() == challenger_bid.json()

        rejected_bid = await client.post(
            f"/api/rooms/{created.room.code}/auction/bids",
            headers={
                "Authorization": f"Bearer {leading_token}",
                "Idempotency-Key": str(uuid4()),
            },
            json={
                "lot_id": lot["lot_id"],
                "amount": lot["opening_bid"],
                "expected_auction_revision": challenger_bid.json()["snapshot"][
                    "auction_revision"
                ],
            },
        )
        assert rejected_bid.status_code == 409
        assert rejected_bid.json()["code"] == "BID_TOO_LOW"
        assert (
            rejected_bid.json()["snapshot"]["current_lot"]["deadline_at"]
            == challenger_deadline
        )

        leader_reentry = await client.post(
            f"/api/rooms/{created.room.code}/auction/bids",
            headers={
                "Authorization": f"Bearer {leading_token}",
                "Idempotency-Key": str(uuid4()),
            },
            json={
                "lot_id": lot["lot_id"],
                "amount": lot["opening_bid"] + 10,
                "expected_auction_revision": challenger_bid.json()["snapshot"][
                    "auction_revision"
                ],
            },
        )
        assert leader_reentry.status_code == 201, leader_reentry.text
        reentry_snapshot = leader_reentry.json()["snapshot"]
        pass_key = str(uuid4())
        pass_response = await client.post(
            f"/api/rooms/{created.room.code}/auction/pass",
            headers={
                "Authorization": f"Bearer {challenger_token}",
                "Idempotency-Key": pass_key,
            },
            json={
                "lot_id": lot["lot_id"],
                "expected_auction_revision": reentry_snapshot["auction_revision"],
            },
        )
        assert pass_response.status_code == 200, pass_response.text
        passed = pass_response.json()
        # The only rival passed, so the lot is awarded at once and the next one opens.
        assert passed["snapshot"]["current_lot"]["lot_id"] != lot["lot_id"]

        replay = await client.post(
            f"/api/rooms/{created.room.code}/auction/pass",
            headers={
                "Authorization": f"Bearer {challenger_token}",
                "Idempotency-Key": pass_key,
            },
            json={
                "lot_id": lot["lot_id"],
                "expected_auction_revision": reentry_snapshot["auction_revision"],
            },
        )
        assert replay.status_code == 200
        assert replay.json() == passed

        reused_key = await client.post(
            f"/api/rooms/{created.room.code}/auction/pass",
            headers={
                "Authorization": f"Bearer {challenger_token}",
                "Idempotency-Key": pass_key,
            },
            json={
                "lot_id": lot["lot_id"],
                "expected_auction_revision": reentry_snapshot["auction_revision"] + 1,
            },
        )
        assert reused_key.status_code == 409
        assert reused_key.json()["code"] == "IDEMPOTENCY_KEY_REUSED"

        lot = passed["snapshot"]["current_lot"]
        await test_db_session.execute(
            update(AuctionLot)
            .where(AuctionLot.id == lot["lot_id"])
            .values(deadline_at=func.clock_timestamp() - text("INTERVAL '1 second'"))
        )
        await test_db_session.commit()
        expired = await client.post(
            f"/api/rooms/{created.room.code}/auction/bids",
            headers={
                "Authorization": f"Bearer {challenger_token}",
                "Idempotency-Key": str(uuid4()),
            },
            json={
                "lot_id": lot["lot_id"],
                "amount": lot["opening_bid"] + 15,
                "expected_auction_revision": passed["snapshot"]["auction_revision"],
            },
        )
        assert expired.status_code == 409
        assert expired.json()["code"] == "LOT_EXPIRED"
        assert expired.json()["snapshot"]["auction_revision"] == (
            passed["snapshot"]["auction_revision"] + 1
        )
        assert expired.json()["snapshot"]["current_lot"]["lot_id"] != lot["lot_id"]

        auction = await test_db_session.scalar(
            select(AuctionSession).where(AuctionSession.room_id == created.room.room_id)
        )
        assert auction is not None
        assert await test_db_session.scalar(
            select(func.count()).select_from(AuctionRoster).where(
                AuctionRoster.auction_id == auction.id
            )
        ) == 1
        assert await test_db_session.scalar(
            select(func.count()).select_from(AuctionCreditLedger).where(
                AuctionCreditLedger.auction_id == auction.id,
                AuctionCreditLedger.entry_type == "purchase",
            )
        ) == 1
        action_ids = (
            await test_db_session.scalars(
                select(AuctionAction.event_id)
                .where(AuctionAction.auction_id == auction.id)
                .order_by(AuctionAction.action_sequence)
            )
        ).all()
        assert len(action_ids) == len(set(action_ids))
        await test_db_session.commit()

        history = await client.get(
            f"/api/rooms/{created.room.code}/auction/history?after_sequence=0&limit=200",
            headers={"Authorization": f"Bearer {created.reconnect_token}"},
        )
        assert history.status_code == 200, history.text
        assert history.json()["items"][-1]["type"] == "lot_opened"

        assert await rooms.close_presence_session(
            created.room.room_id,
            created.player.player_id,
            host_session_id,
        )
        assert await rooms.close_presence_session(
            created.room.room_id,
            joined.player.player_id,
            guest_session_id,
        )
        suspended = await client.get(
            f"/api/rooms/{created.room.code}/auction",
            headers={"Authorization": f"Bearer {created.reconnect_token}"},
        )
        assert suspended.status_code == 200
        assert suspended.json()["status"] == "awaiting_players"
        assert suspended.json()["current_lot"]["deadline_at"] is None
        remaining = suspended.json()["current_lot"]["paused_remaining_ms"]
        assert remaining is not None

        await connect_room_player(
            rooms,
            created.room.code,
            created.room.room_id,
            created.reconnect_token,
        )
        resumed = await client.get(
            f"/api/rooms/{created.room.code}/auction",
            headers={"Authorization": f"Bearer {created.reconnect_token}"},
        )
        assert resumed.status_code == 200
        assert resumed.json()["status"] == "running"
        assert resumed.json()["current_lot"]["deadline_at"] is not None
        assert resumed.json()["current_lot"]["paused_remaining_ms"] is None

        resumed_lot = resumed.json()["current_lot"]
        departed_leader_bid = await client.post(
            f"/api/rooms/{created.room.code}/auction/bids",
            headers={
                "Authorization": f"Bearer {created.reconnect_token}",
                "Idempotency-Key": str(uuid4()),
            },
            json={
                "lot_id": resumed_lot["lot_id"],
                "amount": resumed_lot["opening_bid"],
                "expected_auction_revision": resumed.json()["auction_revision"],
            },
        )
        assert departed_leader_bid.status_code == 201
        await rooms.leave_room(created.room.code, created.reconnect_token)
        awaiting = await client.get(
            f"/api/rooms/{created.room.code}/auction",
            headers={"Authorization": f"Bearer {joined.reconnect_token}"},
        )
        assert awaiting.status_code == 200
        assert awaiting.json()["status"] == "awaiting_players"
        voided_lot = await test_db_session.scalar(
            select(AuctionLot).where(AuctionLot.id == resumed_lot["lot_id"])
        )
        assert voided_lot is not None
        assert voided_lot.state == "voided"
        assert voided_lot.leader_player_id == created.player.player_id
        await test_db_session.commit()

        await connect_room_player(
            rooms,
            created.room.code,
            created.room.room_id,
            joined.reconnect_token,
        )
        after_reconnect = await client.get(
            f"/api/rooms/{created.room.code}/auction",
            headers={"Authorization": f"Bearer {joined.reconnect_token}"},
        )
        assert after_reconnect.status_code == 200
        assert after_reconnect.json()["status"] == "running"
        assert after_reconnect.json()["current_lot"] is not None
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_deadline_worker_recovers_expired_lot_and_is_idempotent(
    test_db_session: AsyncSession,
) -> None:
    await prepare_auction_database(test_db_session)
    _, created, running = await create_running_auction(test_db_session)
    lot = running["current_lot"]
    bid = await AuctionService(test_db_session).submit_bid(
        created.room.code,
        created.reconnect_token,
        uuid4(),
        lot_id=UUID(lot["lot_id"]),
        amount=lot["opening_bid"],
        expected_auction_revision=running["auction_revision"],
    )
    assert bid.status_code == 201
    await test_db_session.execute(
        update(AuctionLot)
        .where(AuctionLot.id == lot["lot_id"])
        .values(deadline_at=func.clock_timestamp() - text("INTERVAL '1 second'"))
    )
    await test_db_session.commit()
    session_factory = async_sessionmaker(
        bind=test_db_session.bind,
        expire_on_commit=False,
    )

    settled = await process_due_lots_once(session_factory)
    settled_again = await process_due_lots_once(session_factory)

    assert settled == 1
    assert settled_again == 0
    expired_lot = await test_db_session.scalar(
        select(AuctionLot).where(AuctionLot.id == lot["lot_id"])
    )
    assert expired_lot is not None
    assert expired_lot.state == "awarded"
    assert await test_db_session.scalar(
        select(func.count()).select_from(AuctionRoster).where(
            AuctionRoster.auction_id == running["auction_id"],
            AuctionRoster.lot_id == lot["lot_id"],
        )
    ) == 1
    assert await test_db_session.scalar(
        select(func.count()).select_from(AuctionCreditLedger).where(
            AuctionCreditLedger.auction_id == running["auction_id"],
            AuctionCreditLedger.lot_id == lot["lot_id"],
            AuctionCreditLedger.entry_type == "purchase",
        )
    ) == 1
    assert await reconcile_auction_invariants(session_factory) == []
    await test_db_session.commit()


@pytest.mark.asyncio
async def test_two_workers_settle_one_expired_lot_once(
    test_db_session: AsyncSession,
) -> None:
    await prepare_auction_database(test_db_session)
    _, _, running = await create_running_auction(test_db_session)
    lot = running["current_lot"]
    await test_db_session.execute(
        update(AuctionLot)
        .where(AuctionLot.id == lot["lot_id"])
        .values(deadline_at=func.clock_timestamp() - text("INTERVAL '1 second'"))
    )
    await test_db_session.commit()
    session_factory = async_sessionmaker(
        bind=test_db_session.bind,
        expire_on_commit=False,
    )

    results = await asyncio.gather(
        process_due_lots_once(session_factory),
        process_due_lots_once(session_factory),
    )

    assert sum(results) == 1
    lot_actions = await test_db_session.scalar(
        select(func.count()).select_from(AuctionAction).where(
            AuctionAction.auction_id == running["auction_id"],
            AuctionAction.lot_id == lot["lot_id"],
            AuctionAction.action_type == "lot_unsold",
        )
    )
    assert lot_actions == 1


@pytest.mark.asyncio
async def test_future_deadline_is_not_settled_by_recovery_scan(
    test_db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await prepare_auction_database(test_db_session)
    _, created, running = await create_running_auction(test_db_session)
    lot = running["current_lot"]
    bid = await AuctionService(test_db_session).submit_bid(
        created.room.code,
        created.reconnect_token,
        uuid4(),
        lot_id=UUID(lot["lot_id"]),
        amount=lot["opening_bid"],
        expected_auction_revision=running["auction_revision"],
    )
    assert bid.status_code == 201
    session_factory = async_sessionmaker(
        bind=test_db_session.bind,
        expire_on_commit=False,
    )

    async def return_stale_candidate(db, *, limit: int) -> list[UUID]:
        assert db is not None
        assert limit > 0
        return [created.room.room_id]

    monkeypatch.setattr(
        auction_reconciliation,
        "find_due_room_ids",
        return_stale_candidate,
    )
    settled = await process_due_lots_once(session_factory)
    current_lot = await test_db_session.scalar(
        select(AuctionLot).where(AuctionLot.id == lot["lot_id"])
    )

    assert settled == 0
    assert current_lot is not None
    assert current_lot.state == "open"


@pytest.mark.asyncio
async def test_due_worker_suspends_when_presence_lease_has_expired(
    test_db_session: AsyncSession,
) -> None:
    await prepare_auction_database(test_db_session)
    _, created, running = await create_running_auction(test_db_session)
    lot = running["current_lot"]
    await test_db_session.execute(
        update(AuctionLot)
        .where(AuctionLot.id == lot["lot_id"])
        .values(deadline_at=func.clock_timestamp() - text("INTERVAL '1 second'"))
    )
    await test_db_session.execute(
        update(RoomPresenceSession)
        .where(
            RoomPresenceSession.room_id == created.room.room_id,
            RoomPresenceSession.player_id == created.player.player_id,
            RoomPresenceSession.disconnected_at.is_(None),
        )
        .values(lease_expires_at=func.clock_timestamp() - text("INTERVAL '1 second'"))
    )
    await test_db_session.commit()
    session_factory = async_sessionmaker(
        bind=test_db_session.bind,
        expire_on_commit=False,
    )

    assert await process_due_lots_once(session_factory) == 1
    auction = await test_db_session.scalar(
        select(AuctionSession).where(AuctionSession.room_id == created.room.room_id)
    )
    suspended_lot = await test_db_session.scalar(
        select(AuctionLot).where(AuctionLot.id == lot["lot_id"])
    )
    assert auction is not None
    assert auction.status == "awaiting_players"
    assert suspended_lot is not None
    assert suspended_lot.state == "unsold"
    assert await test_db_session.scalar(
        select(func.count()).select_from(AuctionLot).where(
            AuctionLot.auction_id == auction.id,
            AuctionLot.state == "open",
        )
    ) == 0


@pytest.mark.asyncio
async def test_failed_worker_transaction_rolls_back_and_can_retry(
    test_db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await prepare_auction_database(test_db_session)
    _, created, running = await create_running_auction(test_db_session)
    lot = running["current_lot"]
    await test_db_session.execute(
        update(AuctionLot)
        .where(AuctionLot.id == lot["lot_id"])
        .values(deadline_at=func.clock_timestamp() - text("INTERVAL '1 second'"))
    )
    await test_db_session.commit()

    original_settle = AuctionService._settle_and_advance

    async def fail_after_settlement(*args, **kwargs):
        await original_settle(*args, **kwargs)
        raise RuntimeError("simulate worker crash before commit")

    monkeypatch.setattr(AuctionService, "_settle_and_advance", fail_after_settlement)
    session_factory = async_sessionmaker(
        bind=test_db_session.bind,
        expire_on_commit=False,
    )
    with pytest.raises(RuntimeError, match="simulate worker crash"):
        async with session_factory() as db:
            await AuctionService(db).settle_expired_lot(created.room.room_id)

    monkeypatch.setattr(AuctionService, "_settle_and_advance", original_settle)
    still_open = await test_db_session.scalar(
        select(AuctionLot).where(AuctionLot.id == lot["lot_id"])
    )
    assert still_open is not None
    assert still_open.state == "open"
    assert await process_due_lots_once(session_factory) == 1
    await test_db_session.commit()


@pytest.mark.asyncio
async def test_auction_websocket_updates_are_committed_ordered_and_room_scoped(
    test_db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await prepare_auction_database(test_db_session)
    test_url = get_verified_test_database_url()
    engine = create_async_engine(test_url, pool_pre_ping=True, poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(room_notifications, "AsyncSessionLocal", session_factory)
    rooms = RoomService(test_db_session)
    created = await rooms.create_room("Auction Host")
    await remove_auto_ai_seats(rooms, created)
    guest = await rooms.join_room(created.room.code, "Auction Guest")
    host_session = await connect_room_player(
        rooms,
        created.room.code,
        created.room.room_id,
        created.reconnect_token,
    )
    guest_session = await connect_room_player(
        rooms,
        created.room.code,
        created.room.room_id,
        guest.reconnect_token,
    )
    initialized = await rooms.initialize_room(
        created.room.code,
        created.reconnect_token,
    )
    auction_service = AuctionService(test_db_session)
    auction_result = await auction_service.create_auction(
        created.room.code,
        created.reconnect_token,
        uuid4(),
    )
    assert auction_result.status_code == 201

    other_room = await rooms.create_room("Different Room")
    other_session = await connect_room_player(
        rooms,
        other_room.room.code,
        other_room.room.room_id,
        other_room.reconnect_token,
    )
    host_socket = EventSocket()
    guest_socket = EventSocket()
    failing_socket = EventSocket(fail_on_send=True)
    other_socket = EventSocket()
    hub = RoomConnectionHub()
    await hub.register(
        created.room.room_id,
        host_socket,
        player_id=created.player.player_id,
        connection_session_id=host_session,
    )
    await hub.register(
        created.room.room_id,
        guest_socket,
        player_id=guest.player.player_id,
        connection_session_id=guest_session,
    )
    await hub.register(
        created.room.room_id,
        failing_socket,
        player_id=created.player.player_id,
        connection_session_id=host_session,
    )
    await hub.register(
        other_room.room.room_id,
        other_socket,
        player_id=other_room.player.player_id,
        connection_session_id=other_session,
    )

    stop_event = asyncio.Event()
    listener = RoomNotificationListener(hub, test_url)
    listener_task = asyncio.create_task(listener.run(stop_event))
    try:
        await asyncio.wait_for(listener.connected.wait(), timeout=5)
        assert await hub.send_snapshot(created.room.room_id, host_socket)
        assert await hub.send_snapshot(created.room.room_id, guest_socket)
        assert host_socket.events[-1]["event_type"] == "auction.snapshot"

        started = await auction_service.start_auction(
            created.room.code,
            created.reconnect_token,
            uuid4(),
            auction_result.body["auction_revision"],
        )
        assert started.status_code == 200
        for _ in range(150):
            if any(
                event["event_type"] == "auction.update"
                for event in host_socket.events
            ) and any(
                event["event_type"] == "auction.update"
                for event in guest_socket.events
            ):
                break
            await asyncio.sleep(0.02)

        host_update = next(
            event
            for event in host_socket.events
            if event["event_type"] == "auction.update"
        )
        guest_update = next(
            event
            for event in guest_socket.events
            if event["event_type"] == "auction.update"
        )
        assert host_update == guest_update
        assert host_update["room_id"] == str(created.room.room_id)
        assert host_update["room_revision"] == initialized.room_revision
        assert host_update["auction_revision"] == started.body["auction_revision"]
        assert host_update["timestamp"] == host_update["payload"]["snapshot"][
            "server_time"
        ]
        changes = host_update["payload"]["changes"]
        assert [change["type"] for change in changes] == [
            "auction.started",
            "auction.lot_opened",
        ]
        assert len({change["event_id"] for change in changes}) == len(changes)
        assert not other_socket.events or all(
            not event["event_type"].startswith("auction.")
            for event in other_socket.events
        )
        assert failing_socket.closed
        assert not any(
            secret in json.dumps(host_update)
            for secret in (created.reconnect_token, guest.reconnect_token)
        )

        event_count = len(host_socket.events)
        async with session_factory() as rollback_session:
            async with rollback_session.begin():
                await rollback_session.execute(
                    text("SELECT pg_notify(:channel, :payload)"),
                    {
                        "channel": "pokedraft_auction_events",
                        "payload": json.dumps(
                            {
                                "room_id": str(created.room.room_id),
                                "auction_id": started.body["auction_id"],
                                "auction_revision": started.body["auction_revision"] + 1,
                                "first_action_sequence": 4,
                                "last_action_sequence": 4,
                                "namespace": "auction",
                            }
                        ),
                    },
                )
                await rollback_session.rollback()
        await asyncio.sleep(0.1)
        assert len(host_socket.events) == event_count

        lot_id = UUID(started.body["current_lot"]["lot_id"])
        await test_db_session.execute(
            update(AuctionLot)
            .where(AuctionLot.id == lot_id)
            .values(deadline_at=func.clock_timestamp() - text("INTERVAL '1 second'"))
        )
        await test_db_session.commit()
        assert await process_due_lots_once(session_factory) == 1
        for _ in range(150):
            updates = [
                event
                for event in host_socket.events
                if event["event_type"] == "auction.update"
                and event["auction_revision"] > started.body["auction_revision"]
            ]
            if updates:
                break
            await asyncio.sleep(0.02)
        assert updates
        assert any(
            change["type"] == "auction.lot_unsold"
            for change in updates[-1]["payload"]["changes"]
        )
        assert not any(
            event["event_type"].startswith("auction.")
            for event in other_socket.events
        )
    finally:
        stop_event.set()
        await listener_task
        await engine.dispose()
