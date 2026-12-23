from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.schemas.valuation import BaseBidOverrideContract
from app.services.valuation import (
    compute_cohort_valuations,
    round_base_bid,
    select_global_source,
)


def test_select_global_source_is_deterministic() -> None:
    candidates = [
        ("pikalytics", "online_mega_separate", "2026-12"),
        ("munchstats", "online_mega_separate", "2026-11"),
        ("munchstats", "online_mega_separate", "2026-12"),
    ]
    assert select_global_source(candidates) == ("munchstats", "online_mega_separate", "2026-12")


def test_round_base_bid_half_up_and_clamped() -> None:
    assert round_base_bid(Decimal("0")) == 10
    assert round_base_bid(Decimal("1")) == 150
    assert round_base_bid(Decimal("0.5")) % 5 == 0


def test_compute_cohort_valuations_renormalization_ties_and_insufficient_data() -> None:
    eligible = ["a", "b", "c", "d"]
    stats = {
        "a": {
            "usage_pct": Decimal("20"),
            "win_rate_pct": Decimal("50"),
            "top_cut_pct": None,
            "championship_pct": None,
        },
        "b": {
            "usage_pct": Decimal("20"),
            "win_rate_pct": Decimal("50"),
            "top_cut_pct": None,
            "championship_pct": None,
        },
        "c": {
            "usage_pct": Decimal("0"),
            "win_rate_pct": Decimal("0"),
            "top_cut_pct": None,
            "championship_pct": None,
        },
        # "d" absent -> all NULL -> insufficient_data
    }
    res = {r["pokemon_id"]: r for r in compute_cohort_valuations(eligible, stats, None)}

    # Equal scores -> equal midrank percentiles
    assert res["a"]["score"] == res["b"]["score"]
    assert res["a"]["percentile"] == res["b"]["percentile"]
    assert res["a"]["base_bid"] == res["b"]["base_bid"] == 100

    # Zero is valid, not insufficient_data
    assert res["c"]["status"] == "valued"
    assert res["c"]["score"] == Decimal("0.000000")
    assert res["c"]["base_bid"] == 10

    # All-NULL -> insufficient_data with NULL score, percentile, base_bid
    assert res["d"]["status"] == "insufficient_data"
    assert res["d"]["score"] is None
    assert res["d"]["percentile"] is None
    assert res["d"]["base_bid"] is None


def test_base_bid_override_contract_validation() -> None:
    valid = BaseBidOverrideContract(
        room_id="room-1",
        pokemon_id="charizard",
        calculated_base_bid=100,
        override_base_bid=125,
        host_player_id="player-1",
        reason="Meta adjustment",
    )
    assert valid.override_base_bid == 125

    with pytest.raises(ValidationError):
        BaseBidOverrideContract(
            room_id="room-1",
            pokemon_id="charizard",
            override_base_bid=12,
            host_player_id="player-1",
        )
