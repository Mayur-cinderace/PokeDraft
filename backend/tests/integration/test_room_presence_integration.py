import asyncio
import subprocess
import sys
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import BACKEND_DIR
from app.models.room import RoomPlayer, RoomPresenceSession, RoomWsTicket
from app.services.room import RoomService, RoomServiceError, hash_secret
from tests.integration.conftest import get_verified_test_database_url


async def prepare_room_database(session: AsyncSession) -> str:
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
    await session.commit()
    return test_url


async def issue_ticket(
    service: RoomService,
    room_code: str,
    reconnect_token: str,
    session_id: UUID | None = None,
) -> tuple[str, UUID]:
    logical_session_id = session_id or uuid4()
    result = await service.issue_websocket_ticket(
        room_code,
        reconnect_token,
        logical_session_id,
    )
    return result.ticket, logical_session_id


async def test_ticket_consumption_binding_hashing_and_expiry(
    test_db_session: AsyncSession,
    caplog: pytest.LogCaptureFixture,
) -> None:
    await prepare_room_database(test_db_session)
    service = RoomService(test_db_session, ws_ticket_lifetime_seconds=60)
    created = await service.create_room("Host")
    assert created.reconnect_token is not None
    assert created.player is not None

    with pytest.raises(RoomServiceError) as invalid_session_id:
        await service.issue_websocket_ticket(
            created.room.code,
            created.reconnect_token,
            str(uuid4()),
        )
    assert invalid_session_id.value.code == "INVALID_REQUEST"

    ticket, session_id = await issue_ticket(
        service,
        created.room.code,
        created.reconnect_token,
    )
    ticket_row = await test_db_session.scalar(
        select(RoomWsTicket).where(RoomWsTicket.ticket_hash == hash_secret(ticket))
    )
    assert ticket_row is not None
    assert ticket_row.ticket_hash == hash_secret(ticket)
    assert ticket.encode() not in ticket_row.ticket_hash
    await test_db_session.commit()

    with pytest.raises(RoomServiceError) as wrong_player:
        await service.consume_websocket_ticket(
            created.room.room_id,
            ticket,
            session_id,
            expected_player_id=uuid4(),
        )
    assert wrong_player.value.code == "WEBSOCKET_TICKET_PLAYER_MISMATCH"

    with pytest.raises(RoomServiceError) as wrong_session:
        await service.consume_websocket_ticket(
            created.room.room_id,
            ticket,
            uuid4(),
        )
    assert wrong_session.value.code == "WEBSOCKET_TICKET_SESSION_MISMATCH"

    other_room = await service.create_room("Other")
    assert other_room.room.room_id != created.room.room_id
    with pytest.raises(RoomServiceError) as wrong_room:
        await service.consume_websocket_ticket(
            other_room.room.room_id,
            ticket,
            session_id,
        )
    assert wrong_room.value.code == "WEBSOCKET_TICKET_ROOM_MISMATCH"

    consumed = await service.consume_websocket_ticket(
        created.room.room_id,
        ticket,
        session_id,
    )
    assert consumed.used_at is not None
    assert consumed.player_id == created.player.player_id
    assert not hasattr(consumed, "ticket_hash")

    player = await test_db_session.get(RoomPlayer, created.player.player_id)
    assert player is not None
    assert player.presence == "connected"
    assert player.reconnect_grace_expires_at is None

    active_session = await test_db_session.scalar(
        select(RoomPresenceSession).where(
            RoomPresenceSession.room_id == created.room.room_id,
            RoomPresenceSession.player_id == created.player.player_id,
            RoomPresenceSession.connection_session_id == session_id,
        )
    )
    assert active_session is not None
    assert active_session.disconnected_at is None
    assert active_session.lease_expires_at is not None
    assert active_session.last_heartbeat_at is not None
    await test_db_session.commit()

    with pytest.raises(RoomServiceError) as reused:
        await service.consume_websocket_ticket(
            created.room.room_id,
            ticket,
            session_id,
        )
    assert reused.value.code == "WEBSOCKET_TICKET_CONSUMED"

    expiring_ticket, expiring_session_id = await issue_ticket(
        RoomService(test_db_session, ws_ticket_lifetime_seconds=60),
        created.room.code,
        created.reconnect_token,
    )
    await test_db_session.execute(
        text(
            """
            UPDATE room_ws_tickets
            SET expires_at = clock_timestamp() - INTERVAL '1 second'
            WHERE ticket_hash = :ticket_hash
            """
        ),
        {"ticket_hash": hash_secret(expiring_ticket)},
    )
    await test_db_session.commit()
    with pytest.raises(RoomServiceError) as expired:
        await service.consume_websocket_ticket(
            created.room.room_id,
            expiring_ticket,
            expiring_session_id,
        )
    assert expired.value.code == "WEBSOCKET_TICKET_EXPIRED"

    with pytest.raises(RoomServiceError) as unknown:
        await service.consume_websocket_ticket(
            created.room.room_id,
            "unknown-ticket-value",
            uuid4(),
        )
    assert unknown.value.code == "WEBSOCKET_TICKET_INVALID"
    assert created.reconnect_token not in caplog.text
    assert ticket not in caplog.text
    assert hash_secret(ticket).hex() not in caplog.text


async def test_concurrent_ticket_consumption_has_one_winner(
    test_db_session: AsyncSession,
) -> None:
    test_url = await prepare_room_database(test_db_session)
    service = RoomService(test_db_session)
    created = await service.create_room("Host")
    assert created.reconnect_token is not None

    ticket, session_id = await issue_ticket(
        service,
        created.room.code,
        created.reconnect_token,
    )
    engine = create_async_engine(test_url, pool_pre_ping=True)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    session_one = session_factory()
    session_two = session_factory()
    try:
        results = await asyncio.gather(
            RoomService(session_one).consume_websocket_ticket(
                created.room.room_id,
                ticket,
                session_id,
            ),
            RoomService(session_two).consume_websocket_ticket(
                created.room.room_id,
                ticket,
                session_id,
            ),
            return_exceptions=True,
        )
        successes = [result for result in results if not isinstance(result, BaseException)]
        failures = [result for result in results if isinstance(result, RoomServiceError)]
        assert len(successes) == 1
        assert len(failures) == 1
        assert failures[0].code == "WEBSOCKET_TICKET_CONSUMED"
    finally:
        await session_one.close()
        await session_two.close()
        await engine.dispose()


async def test_multiple_sessions_heartbeat_and_final_close(
    test_db_session: AsyncSession,
) -> None:
    await prepare_room_database(test_db_session)
    service = RoomService(test_db_session, presence_lease_seconds=30)
    created = await service.create_room("Host")
    assert created.reconnect_token is not None
    assert created.player is not None

    ticket_one, session_one = await issue_ticket(
        service,
        created.room.code,
        created.reconnect_token,
    )
    await service.consume_websocket_ticket(
        created.room.room_id,
        ticket_one,
        session_one,
    )
    first_session = await test_db_session.scalar(
        select(RoomPresenceSession).where(
            RoomPresenceSession.connection_session_id == session_one
        )
    )
    assert first_session is not None and first_session.lease_expires_at is not None
    previous_expiry = first_session.lease_expires_at
    await test_db_session.commit()

    assert await service.refresh_presence_lease(
        created.room.room_id,
        created.player.player_id,
        session_one,
    )
    await test_db_session.refresh(first_session)
    assert first_session.lease_expires_at is not None
    assert first_session.lease_expires_at > previous_expiry
    await test_db_session.commit()

    ticket_two, session_two = await issue_ticket(
        service,
        created.room.code,
        created.reconnect_token,
    )
    await service.consume_websocket_ticket(
        created.room.room_id,
        ticket_two,
        session_two,
    )
    snapshot_before_close = await service.get_snapshot(created.room.code)

    assert await service.close_presence_session(
        created.room.room_id,
        created.player.player_id,
        session_one,
    )
    snapshot_after_first_close = await service.get_snapshot(created.room.code)
    assert snapshot_after_first_close.room_revision == snapshot_before_close.room_revision
    assert next(
        player
        for player in snapshot_after_first_close.players
        if player.player_id == created.player.player_id
    ).presence == "connected"

    assert not await service.refresh_presence_lease(
        created.room.room_id,
        created.player.player_id,
        session_one,
    )
    ticket_three, session_three = await issue_ticket(
        service,
        created.room.code,
        created.reconnect_token,
    )
    await service.consume_websocket_ticket(
        created.room.room_id,
        ticket_three,
        session_three,
    )
    await test_db_session.execute(
        text(
            """
            UPDATE room_presence_sessions
            SET lease_expires_at = clock_timestamp() - INTERVAL '1 second'
            WHERE connection_session_id = :session_id
            """
        ),
        {"session_id": session_two},
    )
    await test_db_session.commit()
    assert await service.reconcile_presence_sessions() == 1
    still_connected = await service.get_snapshot(created.room.code)
    assert still_connected.room_revision == snapshot_before_close.room_revision
    assert next(
        player
        for player in still_connected.players
        if player.player_id == created.player.player_id
    ).presence == "connected"

    assert await service.close_presence_session(
        created.room.room_id,
        created.player.player_id,
        session_three,
    )
    snapshot_after_final_close = await service.get_snapshot(created.room.code)
    host = next(
        player
        for player in snapshot_after_final_close.players
        if player.player_id == created.player.player_id
    )
    assert host.presence == "reconnecting"
    assert host.is_host is True
    assert snapshot_after_final_close.room_revision == snapshot_before_close.room_revision + 1


async def test_expired_lease_reconciliation_and_reconnect_lifecycle(
    test_db_session: AsyncSession,
) -> None:
    await prepare_room_database(test_db_session)
    service = RoomService(test_db_session)
    created = await service.create_room("Host")
    assert created.reconnect_token is not None
    assert created.player is not None

    ticket, session_id = await issue_ticket(
        service,
        created.room.code,
        created.reconnect_token,
    )
    await service.consume_websocket_ticket(
        created.room.room_id,
        ticket,
        session_id,
    )
    await test_db_session.execute(
        text(
            """
            UPDATE room_presence_sessions
            SET lease_expires_at = clock_timestamp() - INTERVAL '1 second'
            WHERE connection_session_id = :session_id
            """
        ),
        {"session_id": session_id},
    )
    await test_db_session.commit()

    assert not await service.refresh_presence_lease(
        created.room.room_id,
        created.player.player_id,
        session_id,
    )
    player = await test_db_session.get(RoomPlayer, created.player.player_id)
    assert player is not None
    assert player.presence == "connected"
    assert player.reconnect_grace_expires_at is None
    await test_db_session.commit()

    assert await service.reconcile_presence_sessions() == 1
    player = await test_db_session.get(RoomPlayer, created.player.player_id)
    assert player is not None
    assert player.presence == "reconnecting"
    assert player.is_host is True
    assert player.reconnect_grace_expires_at is not None
    await test_db_session.commit()

    reconnect_result = await service.reconnect_room(
        created.room.code,
        created.reconnect_token,
    )
    assert reconnect_result.player is not None
    assert reconnect_result.player.presence == "reconnecting"

    reconnect_ticket, new_session_id = await issue_ticket(
        service,
        created.room.code,
        created.reconnect_token,
    )
    await service.consume_websocket_ticket(
        created.room.room_id,
        reconnect_ticket,
        new_session_id,
    )
    snapshot = await service.get_snapshot(created.room.code)
    restored_host = next(
        player
        for player in snapshot.players
        if player.player_id == created.player.player_id
    )
    assert restored_host.presence == "connected"
    assert restored_host.is_host is True


async def test_initialization_does_not_trust_expired_connected_presence(
    test_db_session: AsyncSession,
) -> None:
    await prepare_room_database(test_db_session)
    service = RoomService(test_db_session)
    created = await service.create_room("Host")
    assert created.reconnect_token is not None
    assert created.player is not None

    ticket, session_id = await issue_ticket(
        service,
        created.room.code,
        created.reconnect_token,
    )
    await service.consume_websocket_ticket(
        created.room.room_id,
        ticket,
        session_id,
    )
    await test_db_session.execute(
        text(
            """
            UPDATE room_presence_sessions
            SET lease_expires_at = clock_timestamp() - INTERVAL '1 second'
            WHERE connection_session_id = :session_id
            """
        ),
        {"session_id": session_id},
    )
    await test_db_session.commit()

    with pytest.raises(RoomServiceError) as invalid_initialization:
        await service.initialize_room(
            created.room.code,
            created.reconnect_token,
        )
    assert invalid_initialization.value.code == "INVALID_REQUEST"

    test_db_session.expire_all()
    snapshot = await service.get_snapshot(created.room.code)
    player = next(
        item
        for item in snapshot.players
        if item.player_id == created.player.player_id
    )
    assert snapshot.status == "lobby"
    assert player.presence == "reconnecting"
    assert player.is_host is True


async def test_stale_session_reconciliation_races_with_new_ticket_consumption(
    test_db_session: AsyncSession,
) -> None:
    test_url = await prepare_room_database(test_db_session)
    service = RoomService(test_db_session)
    created = await service.create_room("Host")
    assert created.reconnect_token is not None
    assert created.player is not None

    stale_ticket, stale_session_id = await issue_ticket(
        service,
        created.room.code,
        created.reconnect_token,
    )
    await service.consume_websocket_ticket(
        created.room.room_id,
        stale_ticket,
        stale_session_id,
    )
    current_ticket, current_session_id = await issue_ticket(
        service,
        created.room.code,
        created.reconnect_token,
    )
    await test_db_session.execute(
        text(
            """
            UPDATE room_presence_sessions
            SET lease_expires_at = clock_timestamp() - INTERVAL '1 second'
            WHERE connection_session_id = :session_id
            """
        ),
        {"session_id": stale_session_id},
    )
    await test_db_session.commit()

    engine = create_async_engine(test_url, pool_pre_ping=True)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    reconnect_session = session_factory()
    reconciliation_session = session_factory()
    try:
        consumed, expired_count = await asyncio.gather(
            RoomService(reconnect_session).consume_websocket_ticket(
                created.room.room_id,
                current_ticket,
                current_session_id,
            ),
            RoomService(reconciliation_session).reconcile_presence_sessions(),
        )
        assert consumed.player_id == created.player.player_id
        assert expired_count == 1
    finally:
        await reconnect_session.close()
        await reconciliation_session.close()
        await engine.dispose()

    test_db_session.expire_all()
    snapshot = await service.get_snapshot(created.room.code)
    assert next(
        player
        for player in snapshot.players
        if player.player_id == created.player.player_id
    ).presence == "connected"
    sessions = (
        await test_db_session.scalars(
            select(RoomPresenceSession).where(
                RoomPresenceSession.room_id == created.room.room_id,
                RoomPresenceSession.player_id == created.player.player_id,
            )
        )
    ).all()
    session_states = {
        row.connection_session_id: row.disconnected_at is None
        and row.lease_expires_at is not None
        for row in sessions
    }
    assert session_states[stale_session_id] is False
    assert session_states[current_session_id] is True
    await test_db_session.commit()


async def test_grace_expiry_closes_last_human_and_reconnect_race(
    test_db_session: AsyncSession,
) -> None:
    test_url = await prepare_room_database(test_db_session)
    service = RoomService(test_db_session)
    created = await service.create_room("Host")
    assert created.reconnect_token is not None
    assert created.player is not None

    ticket, session_id = await issue_ticket(
        service,
        created.room.code,
        created.reconnect_token,
    )
    await service.consume_websocket_ticket(
        created.room.room_id,
        ticket,
        session_id,
    )
    await service.close_presence_session(
        created.room.room_id,
        created.player.player_id,
        session_id,
    )
    await test_db_session.execute(
        text(
            """
            UPDATE room_players
            SET reconnect_grace_expires_at = clock_timestamp() - INTERVAL '1 second'
            WHERE id = :player_id
            """
        ),
        {"player_id": created.player.player_id},
    )
    await test_db_session.commit()

    engine = create_async_engine(test_url, pool_pre_ping=True)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    reconnect_session = session_factory()
    reconciliation_session = session_factory()
    try:
        reconnect_result, reconciled = await asyncio.gather(
            RoomService(reconnect_session).reconnect_room(
                created.room.code,
                created.reconnect_token,
            ),
            RoomService(reconciliation_session).reconcile_grace(),
            return_exceptions=True,
        )
        assert isinstance(reconnect_result, RoomServiceError)
        assert reconnect_result.code in {
            "RECONNECT_EXPIRED",
            "INVALID_RECONNECT_CREDENTIAL",
        }
        assert isinstance(reconciled, int)
        assert reconciled in (0, 1)
    finally:
        await reconnect_session.close()
        await reconciliation_session.close()
        await engine.dispose()

    test_db_session.expire_all()
    snapshot = await service.get_snapshot(created.room.code)
    expired_player = next(
        player
        for player in snapshot.players
        if player.player_id == created.player.player_id
    )
    assert expired_player.presence == "left"
    assert snapshot.status == "closed"
    assert snapshot.host_player_id is None
    persisted_player = await test_db_session.get(RoomPlayer, created.player.player_id)
    assert persisted_player is not None
    assert persisted_player.reconnect_token_hash is None
