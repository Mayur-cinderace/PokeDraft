import asyncio
from uuid import UUID, uuid4

import pytest
from sqlalchemy.exc import SQLAlchemyError

import app.services.auction_reconciliation as auction_reconciliation
import app.services.room_notifications as room_notifications
import app.services.room_reconciliation as room_reconciliation
from app.core.config import settings
from app.services.room_notifications import RoomConnectionHub, RoomNotificationListener


@pytest.mark.asyncio
async def test_room_reconciliation_retries_after_unexpected_connection_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stop_event = asyncio.Event()
    attempts = 0

    class SessionContext:
        async def __aenter__(self):
            return object()

        async def __aexit__(self, *_args):
            return False

    class RoomServiceStub:
        def __init__(self, _db) -> None:
            pass

        async def reconcile_presence_sessions(self) -> int:
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise ConnectionRefusedError("database is restarting")
            stop_event.set()
            return 0

        async def reconcile_grace(self) -> int:
            return 0

    monkeypatch.setattr(room_reconciliation, "AsyncSessionLocal", SessionContext)
    monkeypatch.setattr(room_reconciliation, "RoomService", RoomServiceStub)
    monkeypatch.setattr(settings, "room_reconciliation_interval_seconds", 0.001)

    await room_reconciliation.run_room_reconciliation(stop_event)

    assert attempts == 2


@pytest.mark.asyncio
async def test_auction_reconciliation_retries_after_unexpected_connection_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stop_event = asyncio.Event()
    attempts = 0

    async def reconcile(*, include_audit: bool):
        nonlocal attempts
        attempts += 1
        assert include_audit is True
        if attempts == 1:
            raise ConnectionRefusedError("database is restarting")
        stop_event.set()
        return 0, []

    monkeypatch.setattr(
        auction_reconciliation,
        "reconcile_auction_state_once",
        reconcile,
    )
    monkeypatch.setattr(settings, "auction_worker_interval_seconds", 0.001)

    await auction_reconciliation.run_auction_reconciliation(stop_event)

    assert attempts == 2


@pytest.mark.asyncio
async def test_one_failed_room_does_not_block_later_deadline_settlement(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    room_ids = [uuid4(), uuid4()]
    settled: list[UUID] = []

    class TransactionContext:
        async def __aenter__(self):
            return None

        async def __aexit__(self, *_args):
            return False

    class SessionContext:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        def begin(self):
            return TransactionContext()

    async def due_rooms(_db, *, limit: int):
        assert limit == 2
        return room_ids

    async def settle(room_id, _session_factory):
        settled.append(room_id)
        if room_id == room_ids[0]:
            raise SQLAlchemyError("first room unavailable")
        return True

    monkeypatch.setattr(auction_reconciliation, "find_due_room_ids", due_rooms)
    monkeypatch.setattr(auction_reconciliation, "_settle_expired_room", settle)

    class SessionFactory:
        def __call__(self):
            return SessionContext()

    count = await auction_reconciliation.process_due_lots_once(
        SessionFactory(),
        batch_size=2,
    )

    assert count == 1
    assert settled == room_ids


@pytest.mark.asyncio
async def test_notification_listener_reconnects_after_unexpected_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stop_event = asyncio.Event()
    attempts = 0

    async def connect(*_args, **_kwargs):
        nonlocal attempts
        attempts += 1
        if attempts == 2:
            stop_event.set()
        raise RuntimeError("unexpected connection failure")

    monkeypatch.setattr(room_notifications.asyncpg, "connect", connect)
    listener = RoomNotificationListener(RoomConnectionHub(), "postgresql://localhost/db")

    await listener.run(stop_event)

    assert attempts == 2
