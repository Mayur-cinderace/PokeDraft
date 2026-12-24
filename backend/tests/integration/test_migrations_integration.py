import subprocess
import sys

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import BACKEND_DIR
from tests.integration.conftest import get_verified_test_database_url


async def test_feature4_migration_upgrade_downgrade_preserves_feature3(
    test_db_session: AsyncSession,
) -> None:
    test_url = get_verified_test_database_url()

    downgrade = subprocess.run(
        [
            sys.executable,
            "-m",
            "alembic",
            "-x",
            f"db_url={test_url}",
            "downgrade",
            "0003_feature_3_valuation",
        ],
        cwd=BACKEND_DIR,
        capture_output=True,
        text=True,
        check=False,
    )
    assert downgrade.returncode == 0, f"Downgrade to 0003 failed: {downgrade.stderr}"

    feature3_tables = {
        "valuation_versions",
        "pokemon_valuations",
    }
    before_upgrade = await test_db_session.execute(
        text(
            "SELECT tablename FROM pg_tables "
            "WHERE schemaname = 'public' "
            "AND tablename IN ('valuation_versions', 'pokemon_valuations')"
        )
    )
    assert set(before_upgrade.scalars()) == feature3_tables

    upgrade = subprocess.run(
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
    assert upgrade.returncode == 0, f"Upgrade to 0004 failed: {upgrade.stderr}"

    after_upgrade = await test_db_session.execute(
        text(
            "SELECT tablename FROM pg_tables "
            "WHERE schemaname = 'public' "
            "ORDER BY tablename"
        )
    )
    tables = set(after_upgrade.scalars())
    assert {
        "rooms",
        "room_players",
        "room_ws_tickets",
        "room_presence_sessions",
    }.issubset(tables)
    assert feature3_tables.issubset(tables)

    trigger_rows = await test_db_session.execute(
        text(
            "SELECT tgname FROM pg_trigger "
            "WHERE NOT tgisinternal "
            "AND tgname LIKE 'trg_%'"
        )
    )
    triggers = set(trigger_rows.scalars())
    assert {
        "trg_rooms_lifecycle_insert",
        "trg_rooms_lifecycle_update",
        "trg_rooms_host_invariant",
        "trg_room_players_host_invariant",
        "trg_rooms_active_player_count_insert",
        "trg_rooms_active_player_count_update",
        "trg_room_players_active_count",
        "trg_room_players_roster_invariant",
    }.issubset(triggers)

    downgrade_again = subprocess.run(
        [
            sys.executable,
            "-m",
            "alembic",
            "-x",
            f"db_url={test_url}",
            "downgrade",
            "0003_feature_3_valuation",
        ],
        cwd=BACKEND_DIR,
        capture_output=True,
        text=True,
        check=False,
    )
    assert downgrade_again.returncode == 0, (
        f"Downgrade back to 0003 failed: {downgrade_again.stderr}"
    )

    after_downgrade = await test_db_session.execute(
        text(
            "SELECT tablename FROM pg_tables "
            "WHERE schemaname = 'public' "
            "ORDER BY tablename"
        )
    )
    downgraded_tables = set(after_downgrade.scalars())
    assert feature3_tables.issubset(downgraded_tables)
    assert not {
        "rooms",
        "room_players",
        "room_ws_tickets",
        "room_presence_sessions",
    }.intersection(downgraded_tables)
