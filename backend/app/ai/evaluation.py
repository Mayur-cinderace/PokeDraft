"""Pure, deterministic Pokémon evaluation. No I/O, randomness, or database access.

All component scores are normalised to 0..1:

* base      mean of the BST percentile in the pinned dataset and the market signal
            (opening_bid - 10) / 140. Each strategy chooses the blend weight.
* coverage  types newly hit super-effectively by STAB, plus types newly resisted,
            relative to this roster (6 or more new entries saturates at 1).
* overlap   how often the candidate's own types already appear on the roster.
* synergy   how far the candidate raises stats above the roster average.
* cover     share of the team's type weaknesses that the candidate resists.
* role      how much the team lacks the candidate's physical/special/fast/bulky roles.
* marginal  .35 coverage + .3 cover + .2 role + .15 synergy - .2 overlap.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

COVERAGE_WEIGHT = 0.35
COVER_WEIGHT = 0.3
ROLE_WEIGHT = 0.2
SYNERGY_WEIGHT = 0.15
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


def _multiplier(chart: TypeChart, attacking: str, defending: Sequence[str]) -> float:
    product = 1.0
    for defender in defending:
        product *= chart.multipliers.get((attacking, defender), 1)
    return product


def _roles(stats: Sequence[int]) -> tuple[str, ...]:
    if not stats:
        return ()
    hp, attack, defense, sp_attack, sp_defense, speed = stats
    roles = ["physical" if attack >= sp_attack else "special"]
    if speed >= 95:
        roles.append("fast")
    if hp + defense + sp_defense >= 260:
        roles.append("bulky")
    return tuple(roles)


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

    # Defensive partnership: does the candidate resist what the team is weak to?
    weak = [
        a
        for a in chart.types
        if sum(_multiplier(chart, a, m.types) > 1 for m in roster)
        > sum(_multiplier(chart, a, m.types) < 1 for m in roster)
    ]
    cover = (
        sum(_multiplier(chart, a, candidate.types) < 1 for a in weak) / len(weak) if weak else 0.0
    )
    # Role balance: reward roles the team has least of (about two of each is enough).
    owned = [role for m in roster for role in _roles(m.stats)]
    mine = _roles(candidate.stats)
    role = sum(_clamp(1 - owned.count(r) / 2) for r in mine) / len(mine) if mine else 0.0

    marginal = _clamp(
        COVERAGE_WEIGHT * coverage
        + COVER_WEIGHT * cover
        + ROLE_WEIGHT * role
        + SYNERGY_WEIGHT * synergy
        - OVERLAP_PENALTY * overlap
    )
    return Evaluation(candidate.bst_percentile, market, coverage, overlap, synergy, marginal)
