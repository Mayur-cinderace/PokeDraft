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
from app.models.room import Room, RoomPlayer
from app.services.room import RoomService, RoomServiceError
from tests.integration.conftest import get_verified_test_database_url


async def connect_room_player(
    service: RoomService,
    room_id: UUID,
    room_code: str,
    reconnect_token: str,
) -> None:
    session_id = uuid4()
    issued = await service.issue_websocket_ticket(
        room_code,
        reconnect_token,
        session_id,
    )
    await service.consume_websocket_ticket(
        room_id,
        issued.ticket,
        session_id,
    )


async def upgrade_room_migration() -> str:
    test_url = get_verified_test_database_url()
    result = subprocess.run(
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
    assert result.returncode == 0, f"Feature 4 migration failed: {result.stderr}"
    return test_url


async def test_create_join_snapshot_and_revision(
    test_db_session: AsyncSession,
) -> None:
    await upgrade_room_migration()
    await test_db_session.execute(text("TRUNCATE rooms CASCADE"))
    await test_db_session.commit()

    service = RoomService(test_db_session)
    created = await service.create_room("  Host  ")

    assert created.room.code
    assert len(created.room.code) == 6
    assert created.player is not None
    assert created.player.slot == 1
    assert created.player.is_host is True
    assert created.player.presence == "reconnecting"
    assert created.reconnect_token
    assert created.room.room_revision == 1
    assert created.room.status == "lobby"
    assert created.room.human_count == 1
    assert created.room.ai_count == 7
    assert len(created.room.players) == 8
    assert [player.slot for player in created.room.players] == list(range(1, 9))
    assert len({player.player_id for player in created.room.players}) == 8
    assert all(
        player.kind == "ai" and player.ai_strategy == "balanced"
        for player in created.room.players
        if player.kind == "ai"
    )
    ai_rows = (
        await test_db_session.scalars(
            select(RoomPlayer).where(
                RoomPlayer.room_id == created.room.room_id,
                RoomPlayer.kind == "ai",
            )
        )
    ).all()
    assert all(player.reconnect_token_hash is None for player in ai_rows)
    await test_db_session.rollback()

    joined = await service.join_room(created.room.code, "Guest")
    assert joined.player is not None
    assert joined.player.slot == 2
    assert joined.player.join_order > 8
    assert joined.player.presence == "reconnecting"
    assert joined.player.is_host is False
    assert joined.reconnect_token

    snapshot = await service.get_snapshot(created.room.code)
    assert snapshot.room_revision == 2
    assert snapshot.human_count == 2
    assert snapshot.ai_count == 6
    assert len(snapshot.players) == 8


async def test_concurrent_joins_do_not_overallocate(
    test_db_session: AsyncSession,
) -> None:
    test_url = await upgrade_room_migration()
    await test_db_session.execute(text("TRUNCATE rooms CASCADE"))
    await test_db_session.commit()

    service = RoomService(test_db_session)
    created = await service.create_room("Host")
    for index in range(2, 8):
        result = await service.join_room(created.room.code, f"Guest-{index}")
        assert result.player is not None

    snapshot = await service.get_snapshot(created.room.code)
    assert snapshot.human_count == 7

    engine = create_async_engine(test_url, pool_pre_ping=True)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    session1 = session_factory()
    session2 = session_factory()
    try:
        task1 = asyncio.create_task(
            RoomService(session1).join_room(created.room.code, "Concurrent-A")
        )
        task2 = asyncio.create_task(
            RoomService(session2).join_room(created.room.code, "Concurrent-B")
        )
        results = await asyncio.gather(task1, task2, return_exceptions=True)

        successes = [result for result in results if not isinstance(result, BaseException)]
        failures = [result for result in results if isinstance(result, RoomServiceError)]
        assert len(successes) == 1
        assert len(failures) == 1
        assert all(result.code == "ROOM_FULL" for result in failures)

        final = await service.get_snapshot(created.room.code)
        assert final.human_count == 8
        assert final.ai_count == 0
        assert len(final.players) == 8
    finally:
        await session1.close()
        await session2.close()
        await engine.dispose()


async def test_concurrent_joins_replace_distinct_ai_seats(
    test_db_session: AsyncSession,
) -> None:
    test_url = await upgrade_room_migration()
    await test_db_session.execute(text("TRUNCATE rooms CASCADE"))
    await test_db_session.commit()

    service = RoomService(test_db_session)
    created = await service.create_room("Host")
    engine = create_async_engine(test_url, pool_pre_ping=True)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    session1 = session_factory()
    session2 = session_factory()
    try:
        results = await asyncio.gather(
            RoomService(session1).join_room(created.room.code, "Concurrent-A"),
            RoomService(session2).join_room(created.room.code, "Concurrent-B"),
        )

        snapshot = await service.get_snapshot(created.room.code)
        assert all(result.player is not None for result in results)
        assert snapshot.human_count == 3
        assert snapshot.ai_count == 5
        assert len(snapshot.players) == 8
        assert {player.slot for player in snapshot.players} == set(range(1, 9))
        assert len({player.player_id for player in snapshot.players}) == 8
    finally:
        await session1.close()
        await session2.close()
        await engine.dispose()


async def test_concurrent_ai_additions_do_not_overallocate(
    test_db_session: AsyncSession,
) -> None:
    test_url = await upgrade_room_migration()
    await test_db_session.execute(text("TRUNCATE rooms CASCADE"))
    await test_db_session.commit()

    service = RoomService(test_db_session)
    created = await service.create_room("Host")
    assert created.reconnect_token
    for player in created.room.players:
        if player.kind == "ai":
            await service.remove_ai_player(
                created.room.code,
                created.reconnect_token,
                player.player_id,
            )
    for index in range(6):
        await service.add_ai_player(
            created.room.code,
            created.reconnect_token,
            f"CPU-{index + 1}",
        )

    engine = create_async_engine(test_url, pool_pre_ping=True)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    session1 = session_factory()
    session2 = session_factory()
    try:
        results = await asyncio.gather(
            RoomService(session1).add_ai_player(
                created.room.code,
                created.reconnect_token,
                "Concurrent-A",
            ),
            RoomService(session2).add_ai_player(
                created.room.code,
                created.reconnect_token,
                "Concurrent-B",
            ),
            return_exceptions=True,
        )

        successes = [result for result in results if not isinstance(result, BaseException)]
        failures = [
            result for result in results if isinstance(result, RoomServiceError)
        ]
        assert len(successes) == 1
        assert len(failures) == 1
        assert failures[0].code == "ROOM_FULL"

        snapshot = await service.get_snapshot(created.room.code)
        assert snapshot.human_count == 1
        assert snapshot.ai_count == 7
        assert len(snapshot.players) == 8
    finally:
        await session1.close()
        await session2.close()
        await engine.dispose()


async def test_concurrent_leave_operations(
    test_db_session: AsyncSession,
) -> None:
    test_url = await upgrade_room_migration()
    await test_db_session.execute(text("TRUNCATE rooms CASCADE"))
    await test_db_session.commit()

    service = RoomService(test_db_session)
    created = await service.create_room("Host")
    joined = await service.join_room(created.room.code, "Guest")
    assert created.reconnect_token
    assert joined.reconnect_token

    engine = create_async_engine(test_url, pool_pre_ping=True)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    session1 = session_factory()
    session2 = session_factory()
    try:
        task1 = asyncio.create_task(
            RoomService(session1).leave_room(
                created.room.code,
                created.reconnect_token,
            )
        )
        task2 = asyncio.create_task(
            RoomService(session2).leave_room(
                created.room.code,
                joined.reconnect_token,
            )
        )
        results = await asyncio.gather(task1, task2)
        assert all(result.status in {"lobby", "closed"} for result in results)

        final = await service.get_snapshot(created.room.code)
        assert final.status == "closed"
        assert final.human_count == 0
    finally:
        await session1.close()
        await session2.close()
        await engine.dispose()


async def test_host_transfer_last_human_and_leave(
    test_db_session: AsyncSession,
) -> None:
    await upgrade_room_migration()
    await test_db_session.execute(text("TRUNCATE rooms CASCADE"))
    await test_db_session.commit()

    service = RoomService(test_db_session)
    created = await service.create_room("Host")
    joined = await service.join_room(created.room.code, "Next")
    assert created.reconnect_token
    assert joined.reconnect_token
    assert joined.player is not None
    await connect_room_player(
        service,
        created.room.room_id,
        created.room.code,
        joined.reconnect_token,
    )

    snapshot = await service.leave_room(
        created.room.code,
        created.reconnect_token,
    )
    assert snapshot.host_player_id == joined.player.player_id

    closed = await service.leave_room(
        created.room.code,
        joined.reconnect_token,
    )
    assert closed.status == "closed"
    assert closed.host_player_id is None
    assert closed.human_count == 0


async def test_ai_add_remove_and_display_name_authorization(
    test_db_session: AsyncSession,
) -> None:
    await upgrade_room_migration()
    await test_db_session.execute(text("TRUNCATE rooms CASCADE"))
    await test_db_session.commit()

    service = RoomService(test_db_session)
    created = await service.create_room("Host")
    joined = await service.join_room(created.room.code, "Guest")
    assert created.reconnect_token
    assert joined.reconnect_token
    seed_ai = next(player for player in joined.room.players if player.kind == "ai")
    opened = await service.remove_ai_player(
        created.room.code,
        created.reconnect_token,
        seed_ai.player_id,
    )
    assert opened.ai_count == 5

    lobby = await service.update_display_name(
        created.room.code,
        created.reconnect_token,
        "  New Host  ",
    )
    host = next(player for player in lobby.players if player.is_host)
    assert host.display_name == "New Host"

    guest_snapshot = await service.update_display_name(
        created.room.code,
        joined.reconnect_token,
        "Guest Update",
    )
    guest = next(
        player
        for player in guest_snapshot.players
        if player.join_order == joined.player.join_order
    )
    assert guest.display_name == "Guest Update"

    with pytest.raises(RoomServiceError) as unauthorized_ai:
        await service.add_ai_player(
            created.room.code,
            joined.reconnect_token,
            "Unauthorized AI",
        )
    assert unauthorized_ai.value.code == "HOST_REQUIRED"

    ai_snapshot = await service.add_ai_player(
        created.room.code,
        created.reconnect_token,
        "AI Buddy",
    )
    ai = next(player for player in ai_snapshot.players if player.kind == "ai")
    assert ai_snapshot.ai_count == 6

    removed = await service.remove_ai_player(
        created.room.code,
        created.reconnect_token,
        ai.player_id,
    )
    assert removed.ai_count == 5


async def test_initialization_and_concurrent_initialization(
    test_db_session: AsyncSession,
) -> None:
    test_url = await upgrade_room_migration()
    await test_db_session.execute(text("TRUNCATE rooms CASCADE"))
    await test_db_session.commit()

    service = RoomService(test_db_session)
    created = await service.create_room("Host")
    assert created.reconnect_token

    await connect_room_player(
        service,
        created.room.room_id,
        created.room.code,
        created.reconnect_token,
    )

    engine = create_async_engine(test_url, pool_pre_ping=True)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    session1 = session_factory()
    session2 = session_factory()
    try:
        task1 = asyncio.create_task(
            RoomService(session1).initialize_room(
                created.room.code,
                created.reconnect_token,
            )
        )
        task2 = asyncio.create_task(
            RoomService(session2).initialize_room(
                created.room.code,
                created.reconnect_token,
            )
        )
        results = await asyncio.gather(task1, task2)
        revisions = {result.room_revision for result in results}
        assert len(revisions) == 1

        snapshot = await service.get_snapshot(created.room.code)
        assert snapshot.status == "initialized"
        assert snapshot.initialized_at is not None
        assert snapshot.room_revision == 3
        assert snapshot.human_count == 1
        assert snapshot.ai_count == 7
        assert len(snapshot.players) == 8
        locked_players = (
            await test_db_session.scalars(
                select(RoomPlayer).where(RoomPlayer.room_id == created.room.room_id)
            )
        ).all()
        assert all(player.roster_locked_at is not None for player in locked_players)
        await test_db_session.rollback()

        repeated = await service.initialize_room(
            created.room.code,
            created.reconnect_token,
        )
        assert repeated.room_revision == snapshot.room_revision
        assert repeated.human_count == 1
        assert repeated.ai_count == 7
        assert len(repeated.players) == 8
    finally:
        await session1.close()
        await session2.close()
        await engine.dispose()


async def test_reconnect_grace_lock_wait_and_reconciliation(
    test_db_session: AsyncSession,
) -> None:
    test_url = await upgrade_room_migration()
    await test_db_session.execute(text("TRUNCATE rooms CASCADE"))
    await test_db_session.commit()

    service = RoomService(test_db_session)
    created = await service.create_room("Host")
    assert created.reconnect_token
    assert created.player is not None

    past = await test_db_session.scalar(text("SELECT clock_timestamp()"))
    deadline = past + __import__("datetime").timedelta(seconds=1)
    await test_db_session.execute(
        text(
            """
            UPDATE public.room_players
            SET presence = 'reconnecting',
                reconnect_grace_expires_at = :deadline,
                reconnect_token_hash = :token_hash
            WHERE id = :player_id
            """
        ),
        {
            "deadline": deadline,
            "token_hash": __import__("app.services.room", fromlist=["hash_secret"]).hash_secret(
                created.reconnect_token
            ),
            "player_id": created.player.player_id,
        },
    )
    await test_db_session.commit()

    engine = create_async_engine(test_url, pool_pre_ping=True)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    locker = session_factory()
    reconnect_session = session_factory()
    try:
        await locker.begin()
        room = (
            await locker.execute(
                select(Room)
                .where(Room.code == created.room.code)
                .with_for_update()
            )
        ).scalar_one()
        assert room is not None

        reconnect_task = asyncio.create_task(
            RoomService(reconnect_session).reconnect_room(
                created.room.code,
                created.reconnect_token,
            )
        )
        await asyncio.sleep(0.05)
        await asyncio.sleep(1.1)
        await locker.commit()

        with pytest.raises(RoomServiceError) as expired:
            await reconnect_task
        assert expired.value.code == "RECONNECT_EXPIRED"

        snapshot = await service.get_snapshot(created.room.code)
        host_player = next(
            player for player in snapshot.players if player.player_id == created.player.player_id
        )
        assert host_player.presence == "left"
        assert snapshot.status == "closed"
    finally:
        await locker.close()
        await reconnect_session.close()
        await engine.dispose()


async def test_reconciliation_expiry_and_snapshot_revision(
    test_db_session: AsyncSession,
) -> None:
    await upgrade_room_migration()
    await test_db_session.execute(text("TRUNCATE rooms CASCADE"))
    await test_db_session.commit()

    service = RoomService(test_db_session)
    created = await service.create_room("Host")
    assert created.player is not None

    now = await test_db_session.scalar(text("SELECT clock_timestamp()"))
    await test_db_session.execute(
        text(
            """
            UPDATE public.room_players
            SET presence = 'reconnecting',
                reconnect_grace_expires_at = :deadline,
                reconnect_token_hash = :token_hash
            WHERE id = :player_id
            """
        ),
        {
            "deadline": now,
            "token_hash": __import__("app.services.room", fromlist=["hash_secret"]).hash_secret(
                created.reconnect_token or ""
            ),
            "player_id": created.player.player_id,
        },
    )
    await test_db_session.commit()

    reconciled = await service.reconcile_grace(now)
    assert reconciled == 1
    snapshot = await service.get_snapshot(created.room.code)
    assert snapshot.status == "closed"
    assert snapshot.room_revision == 2


async def test_successful_reconnect_and_failed_mutation_rollback(
    test_db_session: AsyncSession,
) -> None:
    await upgrade_room_migration()
    await test_db_session.execute(text("TRUNCATE rooms CASCADE"))
    await test_db_session.commit()

    service = RoomService(test_db_session)
    created = await service.create_room("Host")
    assert created.reconnect_token
    assert created.player is not None

    future = await test_db_session.scalar(text("SELECT clock_timestamp()"))
    from datetime import timedelta

    await test_db_session.execute(
        text(
            """
            UPDATE public.room_players
            SET presence = 'reconnecting',
                reconnect_grace_expires_at = :deadline,
                reconnect_token_hash = :token_hash
            WHERE id = :player_id
            """
        ),
        {
            "deadline": future + timedelta(seconds=60),
            "token_hash": __import__("app.services.room", fromlist=["hash_secret"]).hash_secret(
                created.reconnect_token
            ),
            "player_id": created.player.player_id,
        },
    )
    await test_db_session.commit()

    reconnected = await service.reconnect_room(
        created.room.code,
        created.reconnect_token,
    )
    assert reconnected.player is not None
    assert reconnected.player.presence == "reconnecting"
    assert reconnected.player.is_host is True

    await connect_room_player(
        service,
        created.room.room_id,
        created.room.code,
        created.reconnect_token,
    )

    initialized = await service.initialize_room(
        created.room.code,
        created.reconnect_token,
    )
    assert initialized.status == "initialized"
    snapshot_before = await service.get_snapshot(created.room.code)
    with pytest.raises(RoomServiceError) as full:
        await service.add_ai_player(created.room.code, created.reconnect_token, "AI-2")
    assert full.value.code in {"ROOM_FULL", "ROOM_NOT_LOBBY"}

    snapshot_after = await service.get_snapshot(created.room.code)
    assert snapshot_after.room_revision == snapshot_before.room_revision
