"""Budget guard and the four bidding strategies (pure and deterministic).

value cap = fair_share * (0.4 + 1.6 * priority) * aggression
where fair_share = available credits / open roster slots. The cap is then bounded by
the completion reserve, so no strategy can spend the credits its remaining slots need.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from app.ai.evaluation import Evaluation
from app.domain.auction import (
    MINIMUM_BID_INCREMENT,
    OPENING_BID_FLOOR,
    ROSTER_SIZE,
    minimum_next_bid,
)

STRATEGY_VERSION = "1"
DEFAULT_STRATEGY = "balanced"


@dataclass(frozen=True, slots=True)
class DecisionContext:
    evaluation: Evaluation
    opening_bid: int
    current_high_bid: int | None
    available_credits: int
    roster_count: int
    cheapest_remaining: tuple[int, ...]  # ascending opening bids, current lot excluded
    attempt_no: int = 1
    rival_roster_counts: tuple[int, ...] = ()
    rival_available: tuple[int, ...] = ()
    ai_phase: bool = False

    @property
    def slots(self) -> int:
        return ROSTER_SIZE - self.roster_count

    @property
    def pool_ratio(self) -> float:
        return (len(self.cheapest_remaining) + 1) / max(1, self.slots)


@dataclass(frozen=True, slots=True)
class Decision:
    action: Literal["bid", "pass", "no_action"]
    amount: int | None
    reason: str
    priority: float = 0.0
    maximum_price: int = 0
    reserve: int = 0


def completion_reserve(context: DecisionContext) -> int:
    """Credits to protect for the slots left after winning the current lot."""
    needed = max(0, context.slots - 1)
    cheapest = sum(context.cheapest_remaining[:needed])
    return max(OPENING_BID_FLOOR * needed, cheapest)


@dataclass(frozen=True, slots=True)
class Strategy:
    strategy_id: str
    stat_weight: float  # share of priority from raw quality (the rest is roster fit)
    market_weight: float  # share of raw quality taken from the opening bid
    threshold: float  # minimum priority worth bidding on
    aggression: float

    def tune(self, context: DecisionContext) -> tuple[float, float]:
        return self.threshold, self.aggression

    def increment(self, priority: float, headroom: int) -> int:
        return MINIMUM_BID_INCREMENT

    def priority(self, e: Evaluation) -> float:
        base = (1 - self.market_weight) * e.stat_score + self.market_weight * e.market_score
        return self.stat_weight * base + (1 - self.stat_weight) * e.marginal

    def decide(self, context: DecisionContext) -> Decision:
        if context.slots <= 0:
            return Decision("no_action", None, "roster_full")
        priority = self.priority(context.evaluation)
        threshold, aggression = self.tune(context)
        # With few alternatives left, or no humans left to outbid, filling slots comes first.
        forced = context.pool_ratio <= 3
        if forced:
            threshold, aggression = 0.0, aggression * 1.25
        elif context.ai_phase:
            threshold *= 0.5

        reserve = completion_reserve(context)
        fair_share = context.available_credits / context.slots
        value_cap = fair_share * (0.4 + 1.6 * priority) * aggression
        ceiling = min(value_cap, context.available_credits - reserve)
        if forced:
            # Forced completion: always willing to pay a budget-safe opening price.
            ceiling = max(ceiling, min(context.opening_bid, context.available_credits - reserve))
        cap = max(0, int(ceiling // MINIMUM_BID_INCREMENT) * MINIMUM_BID_INCREMENT)
        next_bid = minimum_next_bid(context.opening_bid, context.current_high_bid)

        def result(action, amount, reason):
            return Decision(action, amount, reason, round(priority, 4), cap, reserve)

        if priority < threshold:
            return result("pass", None, "below_priority_threshold")
        if next_bid > cap:
            return result("pass", None, "price_above_maximum")
        if context.current_high_bid is None:
            return result("bid", next_bid, "opening_bid")
        step = self.increment(priority, cap - context.current_high_bid)
        amount = max(next_bid, min(cap, context.current_high_bid + step))
        return result("bid", amount, "raise")


class Conservative(Strategy):
    pass  # minimum increments, high threshold, low cap


class Aggressive(Strategy):
    def increment(self, priority: float, headroom: int) -> int:
        if priority >= 0.6 and headroom >= 50:
            return 25
        return 10 if headroom >= 20 else MINIMUM_BID_INCREMENT


class Balanced(Strategy):
    def increment(self, priority: float, headroom: int) -> int:
        return 10 if priority >= 0.65 and headroom >= 20 else MINIMUM_BID_INCREMENT


class Adaptive(Strategy):
    def tune(self, context: DecisionContext) -> tuple[float, float]:
        threshold, aggression = self.threshold, self.aggression
        rivals = context.rival_roster_counts
        if rivals:
            behind = sum(rivals) / len(rivals) - context.roster_count
            if behind >= 1:  # fallen behind in roster development
                aggression += min(0.4, 0.1 * behind)
                threshold -= 0.1
        if context.rival_available:
            richest = max(context.rival_available)
            if context.available_credits > richest:  # budget advantage: press it
                aggression += 0.2
            elif context.available_credits < richest / 2:  # outgunned: hunt bargains
                aggression -= 0.2
        if context.pool_ratio < 6:  # opportunities are disappearing
            aggression += 0.25
        if context.attempt_no > 1:  # nobody wanted it: only take it cheaply
            aggression -= 0.15
        return max(0.0, threshold), max(0.5, aggression)

    def increment(self, priority: float, headroom: int) -> int:
        return 10 if headroom >= 40 else MINIMUM_BID_INCREMENT


STRATEGIES: dict[str, Strategy] = {
    "conservative": Conservative("conservative", 0.35, 0.2, 0.42, 0.75),
    "aggressive": Aggressive("aggressive", 0.75, 0.6, 0.35, 1.7),
    "balanced": Balanced("balanced", 0.5, 0.5, 0.36, 1.1),
    "adaptive": Adaptive("adaptive", 0.5, 0.4, 0.36, 1.05),
}


def get_strategy(strategy_id: str | None) -> Strategy:
    if strategy_id is None:
        return STRATEGIES[DEFAULT_STRATEGY]
    if strategy_id not in STRATEGIES:
        raise ValueError(f"Unknown AI strategy: {strategy_id}")
    return STRATEGIES[strategy_id]


def summary(context: DecisionContext, decision: Decision) -> dict[str, Any]:
    e = context.evaluation
    values: Sequence[tuple[str, Any]] = (
        ("priority", decision.priority),
        ("stat", round(e.stat_score, 4)),
        ("market", round(e.market_score, 4)),
        ("coverage", round(e.coverage, 4)),
        ("synergy", round(e.synergy, 4)),
        ("overlap", round(e.overlap, 4)),
        ("available", context.available_credits),
        ("reserve", decision.reserve),
        ("maximum_price", decision.maximum_price),
        ("current_high_bid", context.current_high_bid),
        ("roster_count", context.roster_count),
    )
    return dict(values)
