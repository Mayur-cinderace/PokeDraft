from dataclasses import replace

import pytest

from app.ai.evaluation import Evaluation, PokemonFacts, TypeChart, evaluate
from app.ai.strategies import STRATEGIES, DecisionContext, completion_reserve, get_strategy

CHART = TypeChart(
    {("water", "fire"): 2.0, ("fire", "grass"): 2.0, ("fire", "water"): 0.5},
    ("fire", "grass", "water"),
)
FIRE = PokemonFacts("f", ("fire",), (80,) * 6, 0.7)
WATER = PokemonFacts("w", ("water",), (80,) * 6, 0.7)


def context(**changes) -> DecisionContext:
    base = DecisionContext(
        evaluation=Evaluation(0.8, 0.6, 0.6, 0.0, 0.5, 0.56),
        opening_bid=50,
        current_high_bid=None,
        available_credits=1000,
        roster_count=0,
        cheapest_remaining=(10,) * 200,
    )
    return replace(base, **changes)


def test_roster_changes_the_value_of_the_same_pokemon():
    fresh = evaluate(FIRE, [WATER], CHART, 50)
    duplicate = evaluate(FIRE, [FIRE, FIRE], CHART, 50)
    assert fresh.coverage > duplicate.coverage
    assert duplicate.overlap > fresh.overlap
    assert fresh.marginal > duplicate.marginal


def test_missing_facts_use_only_the_market_signal():
    result = evaluate(None, [], CHART, 80)
    assert result.coverage == result.marginal == 0
    assert result.stat_score == result.market_score == 0.5


def test_strategies_differ_on_the_same_context():
    caps = {name: s.decide(context()).maximum_price for name, s in STRATEGIES.items()}
    assert caps["conservative"] < caps["balanced"] < caps["aggressive"]
    contested = context(current_high_bid=120)
    decisions = {name: s.decide(contested) for name, s in STRATEGIES.items()}
    assert decisions["conservative"].action == "pass"
    assert decisions["aggressive"].amount > decisions["balanced"].amount


def test_adaptive_presses_when_behind():
    calm = STRATEGIES["adaptive"].decide(context(roster_count=2, rival_roster_counts=(2, 2)))
    behind = STRATEGIES["adaptive"].decide(context(roster_count=2, rival_roster_counts=(7, 7)))
    assert behind.maximum_price > calm.maximum_price


@pytest.mark.parametrize("name", list(STRATEGIES))
@pytest.mark.parametrize("available", [10, 50, 95, 100, 400, 1000])
@pytest.mark.parametrize("roster", [0, 5, 9, 10])
@pytest.mark.parametrize("high", [None, 10, 100, 400])
def test_every_bid_is_legal_and_protects_the_reserve(name, available, roster, high):
    ctx = context(
        available_credits=available,
        roster_count=roster,
        current_high_bid=high,
        opening_bid=10,
    )
    decision = STRATEGIES[name].decide(ctx)
    if decision.action != "bid":
        assert decision.amount is None
        return
    assert decision.amount % 5 == 0
    assert decision.amount >= (10 if high is None else high + 5)
    assert decision.amount <= decision.maximum_price
    assert available - decision.amount >= completion_reserve(ctx)


def test_reserve_uses_real_pool_prices_with_the_floor_as_minimum():
    assert completion_reserve(context()) == 90
    assert completion_reserve(context(cheapest_remaining=(40,) * 20)) == 360


def test_unknown_strategy_is_rejected():
    with pytest.raises(ValueError):
        get_strategy("reckless")
