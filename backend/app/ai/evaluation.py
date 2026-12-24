"""Pure, deterministic Pokémon evaluation. No I/O, randomness, or database access.

All component scores are normalised to 0..1:

* base      mean of the BST percentile in the pinned dataset and the market signal
            (opening_bid - 10) / 140. Each strategy chooses the blend weight.
* coverage  types newly hit super-effectively by STAB, plus types newly resisted,
            relative to this roster (6 or more new entries saturates at 1).
* overlap   how often the candidate's own types already appear on the roster.
* synergy   how far the candidate raises stats above the roster average.
* marginal  0.6 * coverage + 0.4 * synergy - 0.2 * overlap.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

COVERAGE_WEIGHT = 0.6
SYNERGY_WEIGHT = 0.4
OVERLAP_PENALTY = 0.2


@dataclass(frozen=True, slots=True)
class PokemonFacts:
    pokemon_id: str
    types: tuple[str, ...]
    stats: tuple[int, ...]  # hp, attack, defense, sp_attack, sp_defense, speed
    bst_percentile: float


@dataclass(frozen=True, slots=True)
class TypeChart:
    multipliers: Mapping[tuple[str, str], float]  # (attacking, defending)
    types: tuple[str, ...]

    def hits(self, attacking: Sequence[str]) -> frozenset[str]:
        return frozenset(
            d for d in self.types if any(self.multipliers.get((a, d), 1) > 1 for a in attacking)
        )

    def resists(self, defending: Sequence[str]) -> frozenset[str]:
        result = set()
        for attacking in self.types:
            product = 1.0
            for defender in defending:
                product *= self.multipliers.get((attacking, defender), 1)
            if defending and product < 1:
                result.add(attacking)
        return frozenset(result)


@dataclass(frozen=True, slots=True)
class Evaluation:
    stat_score: float
    market_score: float
    coverage: float
    overlap: float
    synergy: float
    marginal: float


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, value))


def evaluate(
    candidate: PokemonFacts | None,
    roster: Sequence[PokemonFacts],
    chart: TypeChart,
    opening_bid: int,
) -> Evaluation:
    market = _clamp((opening_bid - 10) / 140)
    if candidate is None:  # no facts: rely on the market signal, invent nothing
        return Evaluation(market, market, 0.0, 0.0, 0.0, 0.0)

    owned_types = [t for member in roster for t in member.types]
    hit = chart.hits(owned_types)
    resisted = frozenset().union(*(chart.resists(m.types) for m in roster))
    new = len(chart.hits(candidate.types) - hit) + len(chart.resists(candidate.types) - resisted)
    coverage = _clamp(new / 6)

    overlap = 0.0
    if candidate.types:
        overlap = sum(_clamp(owned_types.count(t) / 3) for t in candidate.types) / len(
            candidate.types
        )

    if roster and candidate.stats:
        gains = [
            max(0.0, value - sum(m.stats[i] for m in roster) / len(roster)) / 100
            for i, value in enumerate(candidate.stats)
        ]
        synergy = _clamp(sum(gains) / 2)
    else:
        synergy = 0.5

    marginal = _clamp(
        COVERAGE_WEIGHT * coverage + SYNERGY_WEIGHT * synergy - OVERLAP_PENALTY * overlap
    )
    return Evaluation(candidate.bst_percentile, market, coverage, overlap, synergy, marginal)
