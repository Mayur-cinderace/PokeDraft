from decimal import Decimal
from pathlib import Path

import pytest

from app.core.config import ROOT_DIR
from app.schemas.pokemon import CompetitiveStatOut
from app.services.ingestion import IngestionValidationError, compute_manifest


def test_compute_manifest_is_deterministic() -> None:
    source_dir = ROOT_DIR / "data" / "source" / "pokemon-data"
    v1, d1, c1, m1 = compute_manifest(source_dir)
    v2, d2, c2, m2 = compute_manifest(source_dir)

    assert v1 == "1.3.2"
    assert v1 == v2
    assert d1 == d2
    assert c1 == c2
    assert m1 == m2
    assert len(m1) == 12


def test_compute_manifest_fails_on_missing_directory(tmp_path: Path) -> None:
    with pytest.raises(IngestionValidationError, match="Missing required dataset file"):
        compute_manifest(tmp_path)


def test_competitive_stat_preserves_null_never_zero() -> None:
    stat = CompetitiveStatOut(
        ruleset="champions-md",
        source_id="munchstats",
        grouping="online_mega_separate",
        period_label="2026-12",
        usage_pct=Decimal("12.500"),
        win_rate_pct=None,
        top_cut_pct=None,
        championship_pct=None,
        sample_size=None,
    )
    dumped = stat.model_dump()
    assert dumped["win_rate_pct"] is None
    assert dumped["top_cut_pct"] is None
    assert dumped["championship_pct"] is None
