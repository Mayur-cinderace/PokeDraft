import asyncio
import json
import subprocess
import sys
import time
from collections.abc import AsyncGenerator
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool
from starlette.websockets import WebSocketDisconnect

import app.api.room_ws as room_ws_api
import app.services.room_notifications as room_notifications
import app.services.room_reconciliation as room_reconciliation
from app.core.config import BACKEND_DIR, settings
from app.core.database import get_db
from app.main import app
from app.services.room import RoomService
from app.services.room_notifications import (
    ROOM_NOTIFICATION_CHANNEL,
    RoomConnectionHub,
    RoomNotificationListener,
)
from tests.integration.conftest import get_verified_test_database_url


async def prepare_room_database(session: AsyncSession) -> None:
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


class RecordingWebSocket:
    def __init__(self) -> None:
        self.events: list[dict[str, object]] = []

    async def send_json(self, event: dict[str, object]) -> None:
        self.events.append(event)

    async def close(self, code: int = 1000, reason: str | None = None) -> None:
        return None


class DisconnectingWebSocket:
    def __init__(self, authentication: dict[str, str]) -> None:
        self.messages = [
            json.dumps(authentication),
            json.dumps({"type": "room.heartbeat"}),
        ]
        self.events: list[dict[str, object]] = []

    async def accept(self) -> None:
        return None

    async def receive_text(self) -> str:
        if self.messages:
            return self.messages.pop(0)
        raise WebSocketDisconnect(code=1000)

    async def send_json(self, event: dict[str, object]) -> None:
        self.events.append(event)

    async def close(self, code: int = 1000, reason: str | None = None) -> None:
        return None


@pytest.mark.asyncio
async def test_room_notifications_forward_after_commit_and_across_instances(
    test_db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await prepare_room_database(test_db_session)
    test_url = get_verified_test_database_url()
    engine = create_async_engine(test_url, pool_pre_ping=True)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(room_notifications, "AsyncSessionLocal", session_factory)
    room = await RoomService(test_db_session).create_room("Host")
    assert room.reconnect_token is not None
    room_id = room.room.room_id
    socket_one = RecordingWebSocket()
    socket_two = RecordingWebSocket()
    hub_one = RoomConnectionHub()
    hub_two = RoomConnectionHub()
    await hub_one.register(
        room_id,
        socket_one,
        player_id=room.player.player_id,
        connection_session_id=uuid4(),
    )
    await hub_two.register(
        room_id,
        socket_two,
        player_id=room.player.player_id,
        connection_session_id=uuid4(),
    )

    stop_one = asyncio.Event()
    stop_two = asyncio.Event()
    listener_one = RoomNotificationListener(hub_one, test_url)
    listener_two = RoomNotificationListener(hub_two, test_url)
    task_one = asyncio.create_task(listener_one.run(stop_one))
    task_two = asyncio.create_task(listener_two.run(stop_two))
    try:
        await asyncio.wait_for(listener_one.connected.wait(), timeout=5)
        await asyncio.wait_for(listener_two.connected.wait(), timeout=5)

        updated = await RoomService(test_db_session).join_room(
            room.room.code,
            "Guest",
        )
        for _ in range(100):
            if (
                any(
                    event["room_revision"] == updated.room_revision
                    for event in socket_one.events
                )
                and any(
                    event["room_revision"] == updated.room_revision
                    for event in socket_two.events
                )
            ):
                break
            await asyncio.sleep(0.02)

        event_one = next(
            event
            for event in socket_one.events
            if event["room_revision"] == updated.room_revision
        )
        event_two = next(
            event
            for event in socket_two.events
            if event["room_revision"] == updated.room_revision
        )
        assert event_one["event_type"] in {"room.player_joined", "room.snapshot"}
        assert event_two["event_type"] in {"room.player_joined", "room.snapshot"}
        payload_one = event_one["payload"]
        payload_two = event_two["payload"]
        assert isinstance(payload_one, dict)
        assert isinstance(payload_two, dict)
        assert payload_one["human_count"] == 2
        assert payload_one["ai_count"] == 6
        assert len(payload_one["players"]) == 8
        assert payload_two["human_count"] == 2
        assert payload_two["ai_count"] == 6
        assert len(payload_two["players"]) == 8

        rollback_notification = json.dumps(
            {
                "room_id": str(room_id),
                "room_revision": updated.room_revision,
                "event_type": "room.presence_changed",
                "event_id": f"{room_id}:{updated.room_revision}",
                "timestamp": "2026-12-23T00:00:00+00:00",
            },
            separators=(",", ":"),
        )
        async with session_factory() as transaction:
            await transaction.begin()
            await transaction.execute(
                text("SELECT pg_notify(:channel, :payload)"),
                {
                    "channel": ROOM_NOTIFICATION_CHANNEL,
                    "payload": rollback_notification,
                },
            )
            await transaction.rollback()

        await asyncio.sleep(0.2)
        assert len(socket_one.events) == len(socket_two.events)
    finally:
        stop_one.set()
        stop_two.set()
        await asyncio.gather(task_one, task_two)
        await hub_one.unregister(room_id, socket_one)
        await hub_two.unregister(room_id, socket_two)
        await engine.dispose()


@pytest.mark.asyncio
async def test_websocket_authentication_heartbeat_and_timeout(
    test_db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    await prepare_room_database(test_db_session)
    test_url = get_verified_test_database_url()
    engine = create_async_engine(test_url, pool_pre_ping=True, poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def override_database() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            yield session

    monkeypatch.setattr(room_ws_api, "AsyncSessionLocal", session_factory)
    monkeypatch.setattr(room_notifications, "AsyncSessionLocal", session_factory)
    monkeypatch.setattr(room_reconciliation, "AsyncSessionLocal", session_factory)
    monkeypatch.setattr(settings, "database_url", test_url)
    monkeypatch.setattr(
        room_notifications.room_notification_listener,
        "database_url",
        test_url,
    )
    monkeypatch.setattr(settings, "room_ws_authentication_timeout_seconds", 0.1)
    app.dependency_overrides[get_db] = override_database

    ticket = ""
    try:
        with TestClient(app) as client:
            deadline = time.monotonic() + 5
            while (
                not room_notifications.room_notification_listener.connected.is_set()
                and time.monotonic() < deadline
            ):
                await asyncio.sleep(0.01)
            assert room_notifications.room_notification_listener.connected.is_set()

            created = client.post("/api/rooms", json={"display_name": "Host"})
            assert created.status_code == 201
            room = created.json()["room"]
            reconnect_token = created.json()["reconnect_token"]
            room_code = room["code"]
            session_id = uuid4()

            issued = client.post(
                f"/api/rooms/{room_code}/ws-ticket",
                headers={"Authorization": f"Bearer {reconnect_token}"},
                json={"connection_session_id": str(session_id)},
            )
            assert issued.status_code == 200
            ticket = issued.json()["ticket"]

            with client.websocket_connect(f"/api/ws/rooms/{room_code}") as websocket:
                websocket.send_json(
                    {
                        "type": "authenticate",
                        "ticket": ticket,
                        "connection_session_id": str(session_id),
                    }
                )
                snapshot_event = websocket.receive_json()
                assert snapshot_event["event_type"] == "room.snapshot"
                assert snapshot_event["payload"]["room_id"] == room["room_id"]
                assert snapshot_event["payload"]["human_count"] == 1
                assert snapshot_event["payload"]["ai_count"] == 7
                assert len(snapshot_event["payload"]["players"]) == 8
                assert ticket not in str(websocket.scope["path"])

                joined = client.post(
                    f"/api/rooms/{room_code}/join",
                    json={"display_name": "Guest"},
                )
                assert joined.status_code == 201
                update_event = websocket.receive_json()
                assert update_event["event_type"] == "room.player_joined"
                assert update_event["payload"]["human_count"] == 2
                assert update_event["payload"]["ai_count"] == 6
                assert len(update_event["payload"]["players"]) == 8

                websocket.send_json({"type": "room.heartbeat"})
                websocket.close()
                await asyncio.sleep(0.1)

            with client.websocket_connect(f"/api/ws/rooms/{room_code}") as websocket:
                with pytest.raises(WebSocketDisconnect) as timeout:
                    websocket.receive_json()
                assert timeout.value.code == 1008

            mismatched_session = uuid4()
            mismatched_ticket = client.post(
                f"/api/rooms/{room_code}/ws-ticket",
                headers={"Authorization": f"Bearer {reconnect_token}"},
                json={"connection_session_id": str(mismatched_session)},
            )
            assert mismatched_ticket.status_code == 200
            wrong_session = uuid4()
            with client.websocket_connect(f"/api/ws/rooms/{room_code}") as websocket:
                websocket.send_json(
                    {
                        "type": "authenticate",
                        "ticket": mismatched_ticket.json()["ticket"],
                        "connection_session_id": str(wrong_session),
                    }
                )
                with pytest.raises(WebSocketDisconnect) as rejected:
                    websocket.receive_json()
                assert rejected.value.code == 1008

        assert reconnect_token not in caplog.text
        assert ticket not in caplog.text
    finally:
        app.dependency_overrides.pop(get_db, None)
        await engine.dispose()


@pytest.mark.asyncio
async def test_websocket_disconnect_closes_its_presence_session(
    test_db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await prepare_room_database(test_db_session)
    test_url = get_verified_test_database_url()
    engine = create_async_engine(test_url, pool_pre_ping=True)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(room_ws_api, "AsyncSessionLocal", session_factory)
    monkeypatch.setattr(room_notifications, "AsyncSessionLocal", session_factory)

    try:
        created = await RoomService(test_db_session).create_room("Host")
        assert created.reconnect_token is not None
        assert created.player is not None
        connection_session_id = uuid4()
        issued = await RoomService(test_db_session).issue_websocket_ticket(
            created.room.code,
            created.reconnect_token,
            connection_session_id,
        )
        websocket = DisconnectingWebSocket(
            {
                "type": "authenticate",
                "ticket": issued.ticket,
                "connection_session_id": str(connection_session_id),
            }
        )

        await room_ws_api.room_websocket(websocket, created.room.code)

        assert websocket.events[0]["event_type"] == "room.snapshot"
        snapshot = await RoomService(test_db_session).get_snapshot(created.room.code)
        host = next(
            player
            for player in snapshot.players
            if player.player_id == created.player.player_id
        )
        assert host.presence == "reconnecting"
        assert host.is_host is True
    finally:
        await engine.dispose()
