import subprocess
import sys
from collections.abc import AsyncGenerator
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import BACKEND_DIR, settings
from app.core.database import get_db
from app.main import app
from app.models.room import RoomWsTicket
from app.services.room import RoomService, hash_secret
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


def install_database_override(session: AsyncSession) -> None:
    async def override() -> AsyncGenerator[AsyncSession, None]:
        yield session

    app.dependency_overrides[get_db] = override


@pytest.mark.asyncio
async def test_room_api_lifecycle_and_ticket_redaction(
    client: AsyncClient,
    test_db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    await prepare_room_database(test_db_session)
    install_database_override(test_db_session)
    original_update_display_name = RoomService.update_display_name
    delegated_calls: list[tuple[str, str]] = []

    async def tracked_update_display_name(
        service: RoomService,
        room_code: str,
        reconnect_token: str,
        display_name: str | None,
    ):
        delegated_calls.append((room_code, display_name or ""))
        return await original_update_display_name(
            service,
            room_code,
            reconnect_token,
            display_name,
        )

    monkeypatch.setattr(RoomService, "update_display_name", tracked_update_display_name)
    host_token = ""
    guest_token = ""
    ticket = ""
    try:
        created_response = await client.post(
            "/api/rooms",
            json={"display_name": "Host"},
        )
        assert created_response.status_code == 201
        created = created_response.json()
        host_token = created["reconnect_token"]
        room_code = created["room"]["code"]
        host_id = created["player"]["player_id"]
        assert host_token
        assert created["room"]["human_count"] == 1
        assert created["room"]["ai_count"] == 7
        assert len(created["room"]["players"]) == 8
        assert {player["slot"] for player in created["room"]["players"]} == set(
            range(1, 9)
        )

        joined_response = await client.post(
            f"/api/rooms/{room_code}/join",
            json={"display_name": "Guest"},
        )
        assert joined_response.status_code == 201
        assert joined_response.json()["room"]["human_count"] == 2
        assert joined_response.json()["room"]["ai_count"] == 6
        assert len(joined_response.json()["room"]["players"]) == 8
        guest_token = joined_response.json()["reconnect_token"]
        guest_id = joined_response.json()["player"]["player_id"]

        room_service = RoomService(test_db_session)
        for token in (host_token, guest_token):
            connection_session_id = uuid4()
            ticket_result = await room_service.issue_websocket_ticket(
                room_code,
                token,
                connection_session_id,
            )
            await room_service.consume_websocket_ticket(
                UUID(created["room"]["room_id"]),
                ticket_result.ticket,
                connection_session_id,
            )

        headers = {"Authorization": f"Bearer {host_token}"}
        snapshot_response = await client.get(
            f"/api/rooms/{room_code}",
            headers=headers,
        )
        assert snapshot_response.status_code == 200
        assert snapshot_response.json()["human_count"] == 2
        assert snapshot_response.json()["ai_count"] == 6
        assert len(snapshot_response.json()["players"]) == 8
        assert host_token not in snapshot_response.text
        assert guest_token not in snapshot_response.text

        name_response = await client.patch(
            f"/api/rooms/{room_code}/display-name",
            headers=headers,
            json={"display_name": "Host Renamed", "player_id": guest_id},
        )
        assert name_response.status_code == 200
        assert delegated_calls == [(room_code, "Host Renamed")]
        assert next(
            player
            for player in name_response.json()["players"]
            if player["player_id"] == host_id
        )["display_name"] == "Host Renamed"
        assert next(
            player
            for player in name_response.json()["players"]
            if player["player_id"] == guest_id
        )["display_name"] == "Guest"

        forbidden_ai = await client.post(
            f"/api/rooms/{room_code}/players/ai",
            headers={"Authorization": f"Bearer {guest_token}"},
            json={"display_name": "CPU"},
        )
        assert forbidden_ai.status_code == 403
        assert forbidden_ai.json()["code"] == "HOST_REQUIRED"

        ai_response = await client.post(
            f"/api/rooms/{room_code}/players/ai",
            headers=headers,
            json={"display_name": "CPU"},
        )
        assert ai_response.status_code == 409
        assert ai_response.json()["code"] == "ROOM_FULL"

        current_snapshot = await client.get(
            f"/api/rooms/{room_code}",
            headers=headers,
        )
        removable_ai = next(
            player
            for player in current_snapshot.json()["players"]
            if player["kind"] == "ai"
        )
        remove_seed_ai = await client.delete(
            f"/api/rooms/{room_code}/players/{removable_ai['player_id']}/ai",
            headers=headers,
        )
        assert remove_seed_ai.status_code == 200
        assert remove_seed_ai.json()["ai_count"] == 5

        ai_response = await client.post(
            f"/api/rooms/{room_code}/players/ai",
            headers=headers,
            json={"display_name": "CPU"},
        )
        assert ai_response.status_code == 200
        ai_player = next(
            player for player in ai_response.json()["players"] if player["kind"] == "ai"
        )
        assert ai_response.json()["ai_count"] == 6

        removed_ai = await client.delete(
            f"/api/rooms/{room_code}/players/{ai_player['player_id']}/ai",
            headers=headers,
        )
        assert removed_ai.status_code == 200
        assert removed_ai.json()["ai_count"] == 5

        reconnect = await client.post(
            f"/api/rooms/{room_code}/reconnect",
            headers={"Authorization": f"Bearer {guest_token}"},
        )
        assert reconnect.status_code == 200
        assert reconnect.json()["player"]["player_id"] == guest_id
        assert "reconnect_token" not in reconnect.json()

        session_id = str(uuid4())
        ticket_response = await client.post(
            f"/api/rooms/{room_code}/ws-ticket",
            headers=headers,
            json={"connection_session_id": session_id},
        )
        assert ticket_response.status_code == 200
        ticket = ticket_response.json()["ticket"]
        assert ticket
        assert ticket_response.json()["connection_session_id"] == session_id
        assert ticket not in snapshot_response.text
        assert host_token not in str(ticket_response.request.url)
        assert ticket not in str(ticket_response.request.url)
        stored_tickets = (
            await test_db_session.scalars(
                select(RoomWsTicket).where(
                    RoomWsTicket.room_id == created["room"]["room_id"],
                    RoomWsTicket.connection_session_id == session_id,
                )
            )
        ).all()
        assert len(stored_tickets) == 1
        assert stored_tickets[0].ticket_hash == hash_secret(ticket)
        await test_db_session.commit()

        replacement_ticket_response = await client.post(
            f"/api/rooms/{room_code}/ws-ticket",
            headers=headers,
            json={"connection_session_id": session_id},
        )
        assert replacement_ticket_response.status_code == 200
        assert replacement_ticket_response.json()["ticket"] != ticket
        remaining_tickets = (
            await test_db_session.scalars(
                select(RoomWsTicket).where(
                    RoomWsTicket.room_id == created["room"]["room_id"],
                    RoomWsTicket.connection_session_id == session_id,
                )
            )
        ).all()
        assert len(remaining_tickets) == 1
        await test_db_session.commit()

        invalid_credential = "api-test-invalid-credential"
        invalid_ticket = await client.post(
            f"/api/rooms/{room_code}/ws-ticket",
            headers={"Authorization": f"Bearer {invalid_credential}"},
            json={"connection_session_id": str(uuid4())},
        )
        assert invalid_ticket.status_code == 403
        assert invalid_ticket.json()["code"] == "INVALID_RECONNECT_CREDENTIAL"
        assert invalid_credential not in invalid_ticket.text

        invalid_reconnect = await client.post(
            f"/api/rooms/{room_code}/reconnect",
            headers={"Authorization": f"Bearer {invalid_credential}"},
        )
        assert invalid_reconnect.status_code == 403
        assert invalid_reconnect.json()["code"] == "INVALID_RECONNECT_CREDENTIAL"
        assert invalid_credential not in invalid_reconnect.text

        initialized = await client.post(
            f"/api/rooms/{room_code}/initialize",
            headers=headers,
        )
        assert initialized.status_code == 200
        assert initialized.json()["status"] == "initialized"

        invalid_state = await client.post(
            f"/api/rooms/{room_code}/players/ai",
            headers=headers,
            json={},
        )
        assert invalid_state.status_code == 409
        assert invalid_state.json()["code"] == "ROOM_NOT_LOBBY"

        leave = await client.post(
            f"/api/rooms/{room_code}/leave",
            headers={"Authorization": f"Bearer {guest_token}"},
        )
        assert leave.status_code == 200
        assert leave.json()["human_count"] == 1

        unauthenticated = await client.get(f"/api/rooms/{room_code}")
        assert unauthenticated.status_code == 401
        assert unauthenticated.json()["code"] == "UNAUTHORIZED_PLAYER"
        assert host_token not in caplog.text
        assert guest_token not in caplog.text
        assert ticket not in caplog.text
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.mark.asyncio
async def test_room_api_invalid_codes_missing_rooms_and_capacity(
    client: AsyncClient,
    test_db_session: AsyncSession,
) -> None:
    await prepare_room_database(test_db_session)
    install_database_override(test_db_session)
    try:
        invalid_code = await client.post(
            "/api/rooms/bad/join",
            json={},
        )
        assert invalid_code.status_code == 400
        assert invalid_code.json()["code"] == "INVALID_ROOM_CODE"

        missing_room = await client.get(
            "/api/rooms/ABCDEF",
            headers={"Authorization": "Bearer arbitrary"},
        )
        assert missing_room.status_code == 404
        assert missing_room.json()["code"] == "ROOM_NOT_FOUND"

        created = await client.post("/api/rooms", json={})
        assert created.status_code == 201
        room_code = created.json()["room"]["code"]

        for index in range(7):
            joined = await client.post(
                f"/api/rooms/{room_code}/join",
                json={"display_name": f"Player {index}"},
            )
            assert joined.status_code == 201

        full = await client.post(
            f"/api/rooms/{room_code}/join",
            json={},
        )
        assert full.status_code == 409
        assert full.json()["code"] == "ROOM_FULL"
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.mark.asyncio
async def test_room_api_rejects_initialization_without_connected_human(
    client: AsyncClient,
    test_db_session: AsyncSession,
) -> None:
    await prepare_room_database(test_db_session)
    install_database_override(test_db_session)
    try:
        created = await client.post("/api/rooms", json={})
        assert created.status_code == 201
        room_id = created.json()["room"]["room_id"]
        room_code = created.json()["room"]["code"]
        reconnect_token = created.json()["reconnect_token"]

        await test_db_session.execute(
            text(
                """
                UPDATE room_players
                SET presence = 'reconnecting',
                    reconnect_grace_expires_at = clock_timestamp() + INTERVAL '60 seconds'
                WHERE room_id = :room_id
                  AND kind = 'human'
                """
            ),
            {"room_id": room_id},
        )
        await test_db_session.commit()

        response = await client.post(
            f"/api/rooms/{room_code}/initialize",
            headers={"Authorization": f"Bearer {reconnect_token}"},
        )
        assert response.status_code == 400
        assert response.json()["code"] == "INVALID_REQUEST"
        assert reconnect_token not in response.text
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.mark.asyncio
async def test_room_creation_rate_limit_returns_retry_after(
    client: AsyncClient,
    test_db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await prepare_room_database(test_db_session)
    install_database_override(test_db_session)
    monkeypatch.setattr(settings, "room_create_rate_limit_per_minute", 1)
    try:
        first = await client.post("/api/rooms", json={"display_name": "Host"})
        second = await client.post("/api/rooms", json={"display_name": "Host"})

        assert first.status_code == 201
        assert second.status_code == 429
        assert second.json()["detail"]["code"] == "RATE_LIMITED"
        assert int(second.headers["retry-after"]) > 0
    finally:
        app.dependency_overrides.pop(get_db, None)
