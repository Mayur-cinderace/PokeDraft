import subprocess
import sys
import time
from collections.abc import AsyncGenerator

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import BACKEND_DIR, ROOT_DIR
from app.core.database import get_db
from app.main import app
from app.models.pokemon_data import (
    ChampionshipResult,
    CompetitiveStat,
    DatasetVersion,
    MegaEvolution,
    PokemonForm,
)
from app.services.ingestion import IngestionValidationError, ingest_dataset
from tests.integration.conftest import get_verified_test_database_url


async def test_feature_2_end_to_end_on_isolated_test_db(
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

    source_dir = ROOT_DIR / "data" / "source" / "pokemon-data"

    # 1. Full ingestion
    summary = await ingest_dataset(test_db_session, source_dir)
    assert summary["version"] == "1.3.2"
    assert summary["pokemon_forms"] == 1579
    assert summary["mega_evolutions"] == 97
    assert summary["eligibility"] == 382
    assert summary["championship_results"] == 24

    # 2. Idempotent re-import (same version + same checksum)
    summary_2 = await ingest_dataset(test_db_session, source_dir)
    assert summary_2["dataset_version_id"] == summary["dataset_version_id"]

    forms_count = await test_db_session.scalar(
        select(func.count())
        .select_from(PokemonForm)
        .where(PokemonForm.dataset_version_id == summary["dataset_version_id"])
    )
    assert forms_count == 1579

    # 3. Checksum mismatch rejection
    dv = await test_db_session.scalar(
        select(DatasetVersion).where(DatasetVersion.id == summary["dataset_version_id"])
    )
    assert dv is not None
    original_checksum = dv.source_checksum
    dv.source_checksum = "tampered-checksum"
    await test_db_session.commit()

    with pytest.raises(IngestionValidationError, match="different checksum"):
        await ingest_dataset(test_db_session, source_dir)

    dv.source_checksum = original_checksum
    await test_db_session.commit()

    # 4. Separate Mega entries & base links
    charizard_megas = (
        await test_db_session.scalars(
            select(MegaEvolution).where(
                MegaEvolution.dataset_version_id == dv.id,
                MegaEvolution.base_pokemon_id == "charizard",
            )
        )
    ).all()
    assert {m.pokemon_id for m in charizard_megas} == {"charizard-mega-x", "charizard-mega-y"}

    # 5. API endpoints & performance benchmark (< 200ms p95)
    async def _override_db() -> AsyncGenerator[AsyncSession, None]:
        yield test_db_session

    app.dependency_overrides[get_db] = _override_db
    try:
        ds_resp = await client.get("/api/datasets/current")
        assert ds_resp.status_code == 200
        assert ds_resp.json()["version"] == "1.3.2"

        conf_resp = await client.get("/api/pokemon?eligible_only=true&confidence=confirmed")
        assert conf_resp.status_code == 200
        assert conf_resp.json()["total"] == 241

        detail_resp = await client.get("/api/pokemon/charizard-mega-x")
        assert detail_resp.status_code == 200
        detail = detail_resp.json()
        assert detail["base_pokemon"]["pokemon_id"] == "charizard"
        assert len(detail["champions_moves"]) > 0

        # Warm-up + 20 sequential requests
        await client.get("/api/pokemon?page=1&page_size=24")
        latencies_ms: list[float] = []
        for _ in range(20):
            t0 = time.perf_counter()
            r = await client.get("/api/pokemon?page=1&page_size=24")
            latencies_ms.append((time.perf_counter() - t0) * 1000.0)
            assert r.status_code == 200

        latencies_ms.sort()
        p95 = latencies_ms[int(0.95 * len(latencies_ms)) - 1]
        assert p95 < 200.0, f"p95 latency {p95:.2f}ms exceeded 200ms"
    finally:
        app.dependency_overrides.clear()

    # 6. Verify M-C and M-D stats are stored separately
    rulesets = (
        await test_db_session.scalars(
            select(CompetitiveStat.ruleset)
            .where(CompetitiveStat.dataset_version_id == dv.id)
            .distinct()
        )
    ).all()
    assert set(rulesets) == {"champions-mc", "champions-md"}

    # 7. Verify championship_results count
    champ_count = await test_db_session.scalar(
        select(func.count())
        .select_from(ChampionshipResult)
        .where(ChampionshipResult.dataset_version_id == dv.id)
    )
    assert champ_count == 24

    # 8. Verify eligibility confidence breakdown
    elig_counts = (
        await test_db_session.execute(
            text(
                "SELECT confidence, COUNT(*) FROM pokemon_eligibility "
                "WHERE dataset_version_id = :dv_id GROUP BY confidence"
            ),
            {"dv_id": dv.id},
        )
    ).all()
    assert dict(elig_counts) == {"confirmed": 241, "inferred": 139, "unverified": 2}
