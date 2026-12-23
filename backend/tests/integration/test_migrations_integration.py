import subprocess
import sys

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import BACKEND_DIR
from tests.integration.conftest import get_verified_test_database_url


async def test_alembic_baseline_migration_isolated(test_db_session: AsyncSession) -> None:
    """Verify alembic upgrade head initializes alembic_version with zero domain tables."""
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
    assert result.returncode == 0, f"Alembic failed: {result.stderr}"

    tables_res = await test_db_session.execute(
        text(
            "SELECT tablename FROM pg_tables "
            "WHERE schemaname = 'public' ORDER BY tablename"
        )
    )
    tables = {row[0] for row in tables_res.fetchall()}
    assert tables == {"alembic_version"}

    version_res = await test_db_session.execute(text("SELECT version_num FROM alembic_version"))
    versions = [row[0] for row in version_res.fetchall()]
    assert versions == ["0001_baseline"]
