import subprocess
import sys
from collections.abc import AsyncGenerator

import pytest
from httpx import AsyncClient
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import BACKEND_DIR, ROOT_DIR
from app.core.database import get_db
from app.main import app
from app.models.valuation import PokemonValuation
from app.services.ingestion import ingest_dataset
from app.services.valuation import create_valuation_snapshot
from tests.integration.conftest import get_verified_test_database_url


async def test_valuation_snapshot_and_db_constraints_on_test_db(
    client: AsyncClient,
    test_db_session: AsyncSession,
) -> None:
    test_url = get_verified_test_database_url()
    mig = subprocess.run(
        [sys.executable, "-m", "alembic", "-x", f"db_url={test_url}", "upgrade", "head"],
        cwd=BACKEND_DIR,
        capture_output=True,
        text=True,
        check=False,
    )
    assert mig.returncode == 0, f"Alembic failed: {mig.stderr}"

    await ingest_dataset(test_db_session, ROOT_DIR / "data" / "source" / "pokemon-data")
    summary = await create_valuation_snapshot(test_db_session, ruleset="champions-md")

    assert summary["ruleset"] == "champions-md"
    assert summary["valued_count"] + summary["insufficient_data_count"] == 382
    assert summary["valued_count"] > 0

    async def _override_db() -> AsyncGenerator[AsyncSession, None]:
        yield test_db_session

    app.dependency_overrides[get_db] = _override_db
    try:
        cur_resp = await client.get("/api/valuations/current")
        assert cur_resp.status_code == 200
        assert cur_resp.json()["formula_version"] == "v1"

        list_resp = await client.get("/api/valuations?page=1&page_size=24")
        assert list_resp.status_code == 200
        assert list_resp.json()["total"] == 382
    finally:
        app.dependency_overrides.clear()

    # Verify composite FK rejects mismatched dataset_version_id
    bad_row = PokemonValuation(
        valuation_version_id=summary["valuation_version_id"],
        dataset_version_id=summary["dataset_version_id"] + 999,
        pokemon_id="charizard",
        status="insufficient_data",
        score=None,
        percentile=None,
        base_bid=None,
        raw_metrics={},
        normalized_metrics={},
        effective_weights={},
        data_coverage={},
        source_provenance={},
    )
    test_db_session.add(bad_row)
    with pytest.raises(IntegrityError):
        await test_db_session.flush()
    await test_db_session.rollback()
