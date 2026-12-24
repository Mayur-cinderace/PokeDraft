import asyncio
import subprocess
import sys
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import BACKEND_DIR
from tests.integration.conftest import get_verified_test_database_url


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


async def test_room_tables_constraints_host_and_timestamp(
    test_db_session: AsyncSession,
) -> None:
    await upgrade_room_migration()
    await test_db_session.execute(text("TRUNCATE rooms CASCADE"))

    room_id = uuid.uuid4()
    human_id = uuid.uuid4()
    await test_db_session.execute(
        text(
            """
            INSERT INTO public.rooms
                (id, code, status, host_player_id, room_revision, active_player_count, created_at)
            VALUES
                (:room_id, 'ABCDEF', 'lobby', NULL, 0, 0, clock_timestamp())
            """
        ),
        {"room_id": room_id},
    )
    await test_db_session.execute(
        text(
            """
            INSERT INTO public.room_players
                (id, room_id, kind, display_name, slot, join_order, presence, is_host,
                 reconnect_token_hash, created_at)
            VALUES
                (:human_id, :room_id, 'human', 'Player-1', 1, 1, 'connected', false,
                 decode('01', 'hex'), clock_timestamp())
            """
        ),
        {"human_id": human_id, "room_id": room_id},
    )

    await test_db_session.execute(
        text(
            """
            UPDATE public.room_players
            SET is_host = true
            WHERE id = :human_id
            """
        ),
        {"human_id": human_id},
    )
    await test_db_session.execute(
        text(
            """
            UPDATE public.rooms
            SET host_player_id = :human_id
            WHERE id = :room_id
            """
        ),
        {"human_id": human_id, "room_id": room_id},
    )
    await test_db_session.commit()

    await test_db_session.execute(
        text(
            """
            UPDATE public.rooms
            SET host_player_id = NULL
            WHERE id = :room_id
            """
        ),
        {"room_id": room_id},
    )
    with pytest.raises(DBAPIError):
        await test_db_session.commit()
    await test_db_session.rollback()

    await test_db_session.execute(
        text(
            """
            UPDATE public.rooms
            SET status = 'initialized', initialized_at = clock_timestamp()
            WHERE id = :room_id
            """
        ),
        {"room_id": room_id},
    )
    await test_db_session.commit()

    with pytest.raises(DBAPIError):
        await test_db_session.execute(
            text(
                """
                UPDATE public.rooms
                SET initialized_at = NULL
                WHERE id = :room_id
                """
            ),
            {"room_id": room_id},
        )
    await test_db_session.rollback()

    await test_db_session.execute(
        text(
            """
            UPDATE public.rooms
            SET status = 'closed', closed_at = clock_timestamp()
            WHERE id = :room_id
            """
        ),
        {"room_id": room_id},
    )
    await test_db_session.commit()

    with pytest.raises(DBAPIError):
        await test_db_session.execute(
            text(
                """
                UPDATE public.rooms
                SET status = 'lobby', initialized_at = NULL, closed_at = NULL
                WHERE id = :room_id
                """
            ),
            {"room_id": room_id},
        )
    await test_db_session.rollback()


async def test_counter_slot_reassignment_and_initialized_immutability(
    test_db_session: AsyncSession,
) -> None:
    await upgrade_room_migration()
    await test_db_session.execute(text("TRUNCATE rooms CASCADE"))

    room_id = uuid.uuid4()
    await test_db_session.execute(
        text(
            """
            INSERT INTO public.rooms
                (id, code, status, room_revision, active_player_count, created_at)
            VALUES
                (:room_id, 'ABCDE2', 'lobby', 0, 0, clock_timestamp())
            """
        ),
        {"room_id": room_id},
    )

    with pytest.raises(DBAPIError):
        await test_db_session.execute(
            text(
                """
                INSERT INTO public.rooms
                    (id, code, status, room_revision, active_player_count, created_at)
                VALUES
                    (:other_id, 'ABCDE3', 'lobby', 0, 1, clock_timestamp())
                """
            ),
            {"other_id": uuid.uuid4()},
        )
    await test_db_session.rollback()

    await test_db_session.execute(text("TRUNCATE rooms CASCADE"))
    await test_db_session.execute(
        text(
            """
            INSERT INTO public.rooms
                (id, code, status, room_revision, active_player_count, created_at)
            VALUES
                (:room_id, 'ABCDE2', 'lobby', 0, 0, clock_timestamp())
            """
        ),
        {"room_id": room_id},
    )
    player_id = uuid.uuid4()
    await test_db_session.execute(
        text(
            """
            INSERT INTO public.room_players
                (id, room_id, kind, display_name, slot, join_order, presence, is_host,
                 reconnect_token_hash, created_at)
            VALUES
                (:player_id, :room_id, 'ai', 'AI-1', 1, 1, 'connected', false,
                 NULL, clock_timestamp())
            """
        ),
        {"player_id": player_id, "room_id": room_id},
    )
    await test_db_session.commit()
    with pytest.raises(DBAPIError):
        await test_db_session.execute(
            text(
                """
                UPDATE public.rooms
                SET active_player_count = 7
                WHERE id = :room_id
                """
            ),
            {"room_id": room_id},
        )
    await test_db_session.rollback()

    await test_db_session.execute(
        text(
            """
            UPDATE public.room_players
            SET presence = 'left', left_at = clock_timestamp()
            WHERE id = :player_id
            """
        ),
        {"player_id": player_id},
    )
    await test_db_session.commit()

    replacement_id = uuid.uuid4()
    await test_db_session.execute(
        text(
            """
            INSERT INTO public.room_players
                (id, room_id, kind, display_name, slot, join_order, presence, is_host,
                 reconnect_token_hash, created_at)
            VALUES
                (:replacement_id, :room_id, 'ai', 'AI-2', 1, 2, 'connected', false,
                 NULL, clock_timestamp())
            """
        ),
        {"replacement_id": replacement_id, "room_id": room_id},
    )
    await test_db_session.commit()

    await test_db_session.execute(
        text(
            """
            UPDATE public.rooms
            SET status = 'initialized', initialized_at = clock_timestamp()
            WHERE id = :room_id
            """
        ),
        {"room_id": room_id},
    )
    with pytest.raises(DBAPIError):
        await test_db_session.execute(
            text(
                """
                INSERT INTO public.room_players
                    (id, room_id, kind, display_name, slot, join_order, presence, is_host,
                     reconnect_token_hash, created_at)
                VALUES
                    (:other_id, :room_id, 'ai', 'AI-3', 2, 3, 'connected', false,
                     NULL, clock_timestamp())
                """
            ),
            {"other_id": uuid.uuid4(), "room_id": room_id},
        )
    await test_db_session.rollback()


async def test_two_session_concurrent_slot_insert_and_active_count(
    test_db_session: AsyncSession,
) -> None:
    test_url = await upgrade_room_migration()
    await test_db_session.execute(text("TRUNCATE rooms CASCADE"))

    room_id = uuid.uuid4()
    await test_db_session.execute(
        text(
            """
            INSERT INTO public.rooms
                (id, code, status, room_revision, active_player_count, created_at)
            VALUES
                (:room_id, 'FGHJK2', 'lobby', 0, 0, clock_timestamp())
            """
        ),
        {"room_id": room_id},
    )
    for slot in range(1, 8):
        await test_db_session.execute(
            text(
                """
                INSERT INTO public.room_players
                    (id, room_id, kind, display_name, slot, join_order, presence, is_host,
                     reconnect_token_hash, created_at)
                VALUES
                    (:player_id, :room_id, 'ai', :display_name, :slot, :join_order,
                     'connected', false, NULL, clock_timestamp())
                """
            ),
            {
                "player_id": uuid.uuid4(),
                "room_id": room_id,
                "display_name": f"AI-{slot}",
                "slot": slot,
                "join_order": slot,
            },
        )
    await test_db_session.commit()

    engine = create_async_engine(test_url, pool_pre_ping=True)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    session1 = session_factory()
    session2 = session_factory()
    try:
        await session1.begin()
        await session1.execute(
            text(
                """
                INSERT INTO public.room_players
                    (id, room_id, kind, display_name, slot, join_order, presence, is_host,
                     reconnect_token_hash, created_at)
                VALUES
                    (:player_id, :room_id, 'ai', 'AI-8', 8, 8,
                     'connected', false, NULL, clock_timestamp())
                """
            ),
            {"player_id": uuid.uuid4(), "room_id": room_id},
        )

        second_insert = asyncio.create_task(
            session2.execute(
                text(
                    """
                    INSERT INTO public.room_players
                        (id, room_id, kind, display_name, slot, join_order, presence, is_host,
                         reconnect_token_hash, created_at)
                    VALUES
                        (:player_id, :room_id, 'ai', 'AI-9', 8, 9,
                         'connected', false, NULL, clock_timestamp())
                    """
                ),
                {"player_id": uuid.uuid4(), "room_id": room_id},
            )
        )
        await asyncio.sleep(0.2)
        await session1.commit()

        with pytest.raises(DBAPIError):
            await second_insert

        await session2.rollback()
        active_count = await test_db_session.scalar(
            text(
                "SELECT active_player_count FROM public.rooms WHERE id = :room_id"
            ),
            {"room_id": room_id},
        )
        assert active_count == 8
    finally:
        await session1.close()
        await session2.close()
        await engine.dispose()


async def test_truncate_blocked_for_restricted_role(
    test_db_session: AsyncSession,
) -> None:
    await upgrade_room_migration()

    role_name = "pokedraft_room_phase1_test"
    await test_db_session.execute(
        text(
            """
            DO $do$
            BEGIN
                IF EXISTS (
                    SELECT 1 FROM pg_roles
                    WHERE rolname = 'pokedraft_room_phase1_test'
                ) THEN
                    EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.rooms, '
                            'public.room_players, public.room_ws_tickets, '
                            'public.room_presence_sessions '
                            'FROM pokedraft_room_phase1_test';
                    EXECUTE 'REVOKE USAGE ON SCHEMA public '
                            'FROM pokedraft_room_phase1_test';
                END IF;
            END;
            $do$
            """
        )
    )
    await test_db_session.execute(
        text("DROP ROLE IF EXISTS pokedraft_room_phase1_test")
    )
    await test_db_session.execute(text("CREATE ROLE pokedraft_room_phase1_test NOLOGIN"))
    await test_db_session.execute(
        text("GRANT USAGE ON SCHEMA public TO pokedraft_room_phase1_test")
    )
    await test_db_session.execute(
        text(
            "GRANT SELECT, INSERT, UPDATE, DELETE "
            "ON TABLE public.rooms, public.room_players, "
            "public.room_ws_tickets, public.room_presence_sessions "
            "TO pokedraft_room_phase1_test"
        )
    )
    await test_db_session.commit()

    await test_db_session.execute(
        text("SET LOCAL ROLE pokedraft_room_phase1_test")
    )
    with pytest.raises(DBAPIError):
        await test_db_session.execute(text("TRUNCATE public.room_players"))
    await test_db_session.rollback()

    await test_db_session.execute(
        text(
            "REVOKE ALL PRIVILEGES ON TABLE public.rooms, public.room_players, "
            "public.room_ws_tickets, public.room_presence_sessions "
            "FROM pokedraft_room_phase1_test"
        )
    )
    await test_db_session.execute(
        text(
            "REVOKE USAGE ON SCHEMA public "
            "FROM pokedraft_room_phase1_test"
        )
    )
    await test_db_session.execute(text(f'DROP ROLE IF EXISTS "{role_name}"'))
    await test_db_session.commit()
