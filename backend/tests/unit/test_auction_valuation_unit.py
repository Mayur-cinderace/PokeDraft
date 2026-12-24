import pytest

from app.domain.auction import AuctionDomainError, ValuationStatus
from app.models.pokemon_data import PokemonEligibility
from app.models.valuation import PokemonValuation, ValuationVersion
from app.services.auction_valuation import build_auction_pool


def version(
    *,
    version_id: int = 3,
    dataset_version_id: int = 9,
    ruleset: str = "champions-md",
    is_active: bool = True,
) -> ValuationVersion:
    return ValuationVersion(
        id=version_id,
        dataset_version_id=dataset_version_id,
        ruleset=ruleset,
        formula_version="valuation-v1",
        config={},
        is_active=is_active,
    )


def eligibility(
    pokemon_id: str,
    *,
    dataset_version_id: int = 9,
    ruleset: str = "champions-md",
) -> PokemonEligibility:
    return PokemonEligibility(
        dataset_version_id=dataset_version_id,
        pokemon_id=pokemon_id,
        ruleset=ruleset,
        status="eligible",
        confidence="high",
        verification="verified",
        source_id="test-source",
    )


def valuation(
    pokemon_id: str,
    *,
    valuation_version_id: int = 3,
    dataset_version_id: int = 9,
    status: str = "valued",
    base_bid: int | None = 25,
) -> PokemonValuation:
    return PokemonValuation(
        valuation_version_id=valuation_version_id,
        dataset_version_id=dataset_version_id,
        pokemon_id=pokemon_id,
        status=status,
        base_bid=base_bid,
        raw_metrics={},
        normalized_metrics={},
        effective_weights={},
        data_coverage={},
        source_provenance={},
    )


def assert_adapter_error(code: str, action) -> None:
    with pytest.raises(AuctionDomainError) as error:
        action()
    assert error.value.code == code


def test_adapter_uses_pinned_version_cohort_and_form_level_ids() -> None:
    snapshot = version(is_active=False)
    eligibility_rows = (
        eligibility("charizard"),
        eligibility("charizard-mega-x"),
        eligibility("unrelated-dataset", dataset_version_id=10),
        eligibility("unrelated-ruleset", ruleset="other-format"),
    )
    valuation_rows = (
        valuation("charizard", status="valued", base_bid=65),
        valuation("charizard-mega-x", status="insufficient_data", base_bid=None),
    )

    pool = build_auction_pool(snapshot, eligibility_rows, valuation_rows)

    assert [entry.pokemon_id for entry in pool] == ["charizard", "charizard-mega-x"]
    assert pool[0].opening_bid == 65
    assert pool[0].source_base_bid == 65
    assert pool[1].opening_bid == 10
    assert pool[1].source_base_bid is None
    assert pool[1].valuation_status == ValuationStatus.INSUFFICIENT_DATA
    assert all(entry.valuation_version_id == 3 for entry in pool)
    assert all(entry.dataset_version_id == 9 for entry in pool)
    assert all(entry.formula_version == "valuation-v1" for entry in pool)


def test_adapter_rejects_mixed_version_or_dataset_valuation_rows() -> None:
    for row in (
        valuation("pikachu", valuation_version_id=4),
        valuation("pikachu", dataset_version_id=10),
    ):
        assert_adapter_error(
            "MIXED_VALUATION_SNAPSHOT",
            lambda row=row: build_auction_pool(
                version(),
                (eligibility("pikachu"),),
                (row,),
            ),
        )


def test_adapter_requires_exact_eligible_valuation_cohort() -> None:
    assert_adapter_error(
        "VALUATION_COHORT_MISMATCH",
        lambda: build_auction_pool(
            version(),
            (eligibility("pikachu"), eligibility("raichu")),
            (valuation("pikachu"),),
        ),
    )
    assert_adapter_error(
        "VALUATION_COHORT_MISMATCH",
        lambda: build_auction_pool(
            version(),
            (eligibility("pikachu"),),
            (valuation("pikachu"), valuation("raichu")),
        ),
    )


def test_adapter_rejects_duplicate_rows_and_invalid_snapshot_ruleset() -> None:
    assert_adapter_error(
        "DUPLICATE_ELIGIBILITY",
        lambda: build_auction_pool(
            version(),
            (eligibility("pikachu"), eligibility("pikachu")),
            (valuation("pikachu"),),
        ),
    )
    assert_adapter_error(
        "DUPLICATE_VALUATION",
        lambda: build_auction_pool(
            version(),
            (eligibility("pikachu"),),
            (valuation("pikachu"), valuation("pikachu")),
        ),
    )
    assert_adapter_error(
        "VALUATION_RULESET_MISMATCH",
        lambda: build_auction_pool(
            version(ruleset="other-format"),
            (),
            (),
        ),
    )


@pytest.mark.parametrize(
    ("status", "base_bid", "code"),
    [
        ("valued", None, "INVALID_VALUATION"),
        ("insufficient_data", 10, "INVALID_VALUATION"),
        ("unknown", 10, "INVALID_VALUATION_STATUS"),
        ("valued", 155, "INVALID_OPENING_BID"),
        ("valued", 27, "INVALID_OPENING_BID"),
    ],
)
def test_adapter_rejects_invalid_existing_valuation_data(
    status: str,
    base_bid: int | None,
    code: str,
) -> None:
    assert_adapter_error(
        code,
        lambda: build_auction_pool(
            version(),
            (eligibility("pikachu"),),
            (valuation("pikachu", status=status, base_bid=base_bid),),
        ),
    )
