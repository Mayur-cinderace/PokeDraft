from collections.abc import Iterable

from app.domain.auction import (
    AUCTION_RULESET,
    AuctionDomainError,
    AuctionPoolEntry,
    ValuationStatus,
    OPENING_BID_FLOOR,
    opening_bid_from_valuation,
)
from app.models.pokemon_data import PokemonEligibility
from app.models.valuation import PokemonValuation, ValuationVersion


def build_auction_pool(
    valuation_version: ValuationVersion,
    eligibility_rows: Iterable[PokemonEligibility],
    valuation_rows: Iterable[PokemonValuation],
) -> tuple[AuctionPoolEntry, ...]:
    """Build deterministic domain entries from one pinned Feature 3 snapshot."""
    version_id = valuation_version.id
    dataset_version_id = valuation_version.dataset_version_id
    ruleset = valuation_version.ruleset
    formula_version = valuation_version.formula_version

    if (
        type(version_id) is not int
        or version_id <= 0
        or type(dataset_version_id) is not int
        or dataset_version_id <= 0
        or not isinstance(ruleset, str)
        or not ruleset
        or not isinstance(formula_version, str)
        or not formula_version
    ):
        raise AuctionDomainError(
            "INVALID_VALUATION_SNAPSHOT",
            "Valuation snapshot metadata is incomplete.",
        )
    if ruleset != AUCTION_RULESET:
        raise AuctionDomainError(
            "VALUATION_RULESET_MISMATCH",
            f"Auction requires the {AUCTION_RULESET} valuation ruleset.",
        )

    eligible_ids: set[str] = set()
    for row in eligibility_rows:
        if row.dataset_version_id != dataset_version_id or row.ruleset != ruleset:
            continue
        if not isinstance(row.pokemon_id, str) or not row.pokemon_id:
            raise AuctionDomainError(
                "INVALID_ELIGIBILITY_ROW",
                "Eligible Pokémon rows require a form ID.",
            )
        if row.pokemon_id in eligible_ids:
            raise AuctionDomainError(
                "DUPLICATE_ELIGIBILITY",
                "The pinned eligibility cohort contains a duplicate form ID.",
            )
        eligible_ids.add(row.pokemon_id)

    valuations_by_id: dict[str, PokemonValuation] = {}
    for row in valuation_rows:
        if row.valuation_version_id != version_id or row.dataset_version_id != dataset_version_id:
            raise AuctionDomainError(
                "MIXED_VALUATION_SNAPSHOT",
                "Valuation rows must belong to the pinned version and dataset.",
            )
        if not isinstance(row.pokemon_id, str) or not row.pokemon_id:
            raise AuctionDomainError(
                "INVALID_VALUATION_ROW",
                "Valuation rows require a form ID.",
            )
        if row.pokemon_id in valuations_by_id:
            raise AuctionDomainError(
                "DUPLICATE_VALUATION",
                "The pinned valuation snapshot contains a duplicate form ID.",
            )
        if row.pokemon_id not in eligible_ids:
            raise AuctionDomainError(
                "VALUATION_COHORT_MISMATCH",
                "A valuation row is not in the pinned eligible cohort.",
            )
        valuations_by_id[row.pokemon_id] = row

    if eligible_ids != valuations_by_id.keys():
        raise AuctionDomainError(
            "VALUATION_COHORT_MISMATCH",
            "The pinned valuation snapshot does not contain every eligible form.",
        )

    entries = []
    for pokemon_id in sorted(eligible_ids):
        valuation = valuations_by_id[pokemon_id]
        try:
            valuation_status = ValuationStatus(valuation.status)
        except (TypeError, ValueError) as exc:
            raise AuctionDomainError(
                "INVALID_VALUATION_STATUS",
                f"Unsupported valuation status for Pokémon {pokemon_id}.",
            ) from exc

        opening_bid = opening_bid_from_valuation(
            valuation_status,
            valuation.base_bid,
        )
        entries.append(
            AuctionPoolEntry(
                valuation_version_id=version_id,
                dataset_version_id=dataset_version_id,
                ruleset=ruleset,
                formula_version=formula_version,
                pokemon_id=pokemon_id,
                valuation_status=valuation_status,
                source_base_bid=valuation.base_bid,
                opening_bid=OPENING_BID_FLOOR,
            )
        )

    return tuple(entries)
