from datetime import UTC, datetime, timedelta
from random import Random
from uuid import uuid4

import pytest

from app.domain.auction import (
    BID_PRESETS,
    LOT_DURATION_SECONDS,
    MAX_LOT_ATTEMPTS,
    OPENING_BID_CEILING,
    OPENING_BID_FLOOR,
    ROSTER_SIZE,
    STARTING_CREDITS,
    AuctionDomainError,
    AuctionPoolEntry,
    AuctionState,
    LotProfile,
    LotState,
    ValuationStatus,
    arrange_initial_pool,
    bid_preset_amounts,
    calculate_available_credits,
    is_deadline_expired,
    is_player_passed,
    is_roster_complete,
    lot_deadline,
    maximum_bid,
    may_reauction,
    minimum_next_bid,
    next_lot_attempt,
    opening_bid_from_valuation,
    record_pass,
    remaining_lot_milliseconds,
    shuffle_initial_pool,
    validate_auction_transition,
    validate_award,
    validate_bid,
    validate_budget,
    validate_idempotency_replay,
    validate_lot_transition,
    validate_opening_bid,
    validate_pass,
    validate_pokemon_unowned,
    validate_roster_add,
)
from app.schemas.auction import AuctionErrorOut, AuctionSnapshotOut


def assert_domain_error(code: str, action) -> None:
    with pytest.raises(AuctionDomainError) as error:
        action()
    assert error.value.code == code


def test_auction_state_transition_table() -> None:
    allowed = {
        AuctionState.READY: {
            AuctionState.RUNNING,
            AuctionState.INCOMPLETE,
        },
        AuctionState.RUNNING: {
            AuctionState.AWAITING_PLAYERS,
            AuctionState.AWAITING_AI,
            AuctionState.COMPLETED,
            AuctionState.INCOMPLETE,
        },
        AuctionState.AWAITING_PLAYERS: {
            AuctionState.RUNNING,
            AuctionState.INCOMPLETE,
        },
        AuctionState.AWAITING_AI: {AuctionState.RUNNING, AuctionState.INCOMPLETE},
        AuctionState.COMPLETED: set(),
        AuctionState.INCOMPLETE: set(),
    }

    for current in AuctionState:
        for target in AuctionState:
            if target == current or target in allowed[current]:
                validate_auction_transition(current, target)
            else:
                assert_domain_error(
                    "INVALID_AUCTION_TRANSITION",
                    lambda current=current, target=target: validate_auction_transition(
                        current,
                        target,
                    ),
                )

    assert_domain_error(
        "INVALID_AUCTION_STATE",
        lambda: validate_auction_transition("unknown", AuctionState.READY),
    )


def test_lot_state_transition_table_and_attempt_limit() -> None:
    allowed = {
        LotState.QUEUED: {LotState.OPEN},
        LotState.OPEN: {LotState.AWARDED, LotState.UNSOLD, LotState.VOIDED},
        LotState.AWARDED: set(),
        LotState.UNSOLD: set(),
        LotState.VOIDED: set(),
    }
    for current in LotState:
        for target in LotState:
            if target == current or target in allowed[current]:
                validate_lot_transition(current, target)
            else:
                assert_domain_error(
                    "INVALID_LOT_TRANSITION",
                    lambda current=current, target=target: validate_lot_transition(
                        current,
                        target,
                    ),
                )

    assert next_lot_attempt(0) == 1
    assert next_lot_attempt(1) == 2
    assert next_lot_attempt(2) == MAX_LOT_ATTEMPTS
    assert may_reauction(1) is True
    assert may_reauction(2) is True
    assert may_reauction(3) is False
    assert_domain_error("REAUCTION_LIMIT_REACHED", lambda: next_lot_attempt(3))
    assert_domain_error("INVALID_ATTEMPT_NUMBER", lambda: may_reauction(0))


@pytest.mark.parametrize("opening_bid", [OPENING_BID_FLOOR, 55, OPENING_BID_CEILING])
def test_opening_bid_boundaries_accept_valid_values(opening_bid: int) -> None:
    validate_opening_bid(opening_bid)


@pytest.mark.parametrize("opening_bid", [True, 5, 9, 12, 155, 1000])
def test_opening_bid_rejects_out_of_range_or_non_five_credit_values(opening_bid: int) -> None:
    assert_domain_error("INVALID_OPENING_BID", lambda: validate_opening_bid(opening_bid))


def test_insufficient_data_uses_floor_without_revaluing() -> None:
    assert opening_bid_from_valuation("insufficient_data", None) == OPENING_BID_FLOOR
    assert opening_bid_from_valuation("valued", 75) == 75
    assert_domain_error(
        "INVALID_VALUATION",
        lambda: opening_bid_from_valuation("insufficient_data", 15),
    )
    assert_domain_error(
        "INVALID_VALUATION",
        lambda: opening_bid_from_valuation("valued", None),
    )
    assert_domain_error(
        "INVALID_VALUATION_STATUS",
        lambda: opening_bid_from_valuation("unavailable", None),
    )


def test_bid_minimums_presets_and_credit_granularity() -> None:
    assert minimum_next_bid(20, None) == 20
    assert minimum_next_bid(20, 45) == 50
    assert BID_PRESETS == (5, 10, 25)
    assert bid_preset_amounts(20, None) == {5: 25, 10: 30, 25: 45}
    assert bid_preset_amounts(20, 45) == {5: 50, 10: 55, 25: 70}
    assert_domain_error("INVALID_CURRENT_BID", lambda: minimum_next_bid(20, 17))
    assert_domain_error("INVALID_CURRENT_BID", lambda: minimum_next_bid(20, 21))


def valid_bid_args(**overrides):
    now = datetime(2026, 1, 1, tzinfo=UTC)
    args = {
        "auction_state": AuctionState.RUNNING,
        "lot_state": LotState.OPEN,
        "expected_auction_revision": 5,
        "current_auction_revision": 5,
        "lot_id": uuid4(),
        "current_lot_id": None,
        "player_id": uuid4(),
        "leader_player_id": None,
        "amount": 10,
        "opening_bid": 10,
        "current_high_bid": None,
        "spent_credits": 0,
        "reserved_credits": 0,
        "roster_count": 0,
        "is_human": True,
        "is_connected": True,
        "is_passed": False,
        "deadline_at": now + timedelta(seconds=LOT_DURATION_SECONDS),
        "database_now": now,
    }
    args["current_lot_id"] = args["lot_id"]
    args.update(overrides)
    return args


def test_valid_bid_and_budget_boundaries() -> None:
    validate_bid(**valid_bid_args(amount=910))
    validate_budget(STARTING_CREDITS, 0)
    assert calculate_available_credits(900, 100) == 0
    assert_domain_error(
        "INSUFFICIENT_CREDITS",
        lambda: validate_bid(**valid_bid_args(amount=1005)),
    )
    assert_domain_error(
        "INSUFFICIENT_CREDITS",
        lambda: validate_bid(**valid_bid_args(amount=915)),
    )
    assert_domain_error(
        "INSUFFICIENT_CREDITS",
        lambda: validate_bid(
            **valid_bid_args(amount=815, spent_credits=100, roster_count=0)
        ),
    )
    assert_domain_error("INVALID_BUDGET", lambda: calculate_available_credits(1001))
    assert_domain_error("INVALID_BUDGET", lambda: calculate_available_credits(-1))
    assert maximum_bid(1000, 0) == 910
    assert maximum_bid(1000, 8) == 990
    assert maximum_bid(1000, 9) == 1000
    assert maximum_bid(1000, 10) == 0


@pytest.mark.parametrize(
    ("overrides", "code"),
    [
        ({"amount": 12}, "BID_NOT_MULTIPLE_OF_5"),
        ({"amount": 5}, "BID_TOO_LOW"),
        ({"current_high_bid": 20, "amount": 20}, "BID_TOO_LOW"),
        ({"player_id": uuid4(), "leader_player_id": None, "is_human": False}, "AI_CANNOT_BID"),
        ({"is_connected": False}, "PLAYER_NOT_CONNECTED"),
        ({"is_passed": True}, "PLAYER_PASSED"),
        ({"roster_count": 10}, "ROSTER_FULL"),
        ({"expected_auction_revision": 4}, "AUCTION_REVISION_CONFLICT"),
        ({"auction_state": AuctionState.AWAITING_PLAYERS}, "AUCTION_NOT_RUNNING"),
        ({"lot_state": LotState.QUEUED}, "LOT_NOT_OPEN"),
        ({"current_lot_id": uuid4()}, "LOT_NOT_CURRENT"),
    ],
)
def test_bid_rejection_cases(overrides: dict, code: str) -> None:
    args = valid_bid_args(**overrides)
    if "leader_player_id" not in overrides:
        args["leader_player_id"] = (
            args["player_id"] if code == "CURRENT_LEADER_CANNOT_BID" else None
        )
    assert_domain_error(code, lambda: validate_bid(**args))


def test_current_leader_cannot_bid_and_expired_lot_rejects_bid() -> None:
    args = valid_bid_args()
    args["leader_player_id"] = args["player_id"]
    assert_domain_error("CURRENT_LEADER_CANNOT_BID", lambda: validate_bid(**args))

    args = valid_bid_args(deadline_at=datetime(2026, 1, 1, tzinfo=UTC))
    assert_domain_error("LOT_EXPIRED", lambda: validate_bid(**args))


def test_pass_and_reentry_rules_do_not_change_deadline() -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    deadline = now + timedelta(seconds=37)
    pass_result = record_pass(7, deadline)
    assert pass_result.passed_at_bid_sequence == 7
    assert pass_result.deadline_at == deadline
    assert is_player_passed(7, 7) is True
    assert is_player_passed(7, 8) is False
    assert is_player_passed(None, 7) is False

    pass_args = {
        "auction_state": AuctionState.RUNNING,
        "lot_state": LotState.OPEN,
        "expected_auction_revision": 2,
        "current_auction_revision": 2,
        "lot_id": uuid4(),
        "current_lot_id": None,
        "player_id": uuid4(),
        "leader_player_id": None,
        "is_human": True,
        "is_connected": True,
        "is_already_passed": False,
        "deadline_at": deadline,
        "database_now": now,
    }
    pass_args["current_lot_id"] = pass_args["lot_id"]
    validate_pass(**pass_args)
    assert pass_args["deadline_at"] == deadline

    pass_args["leader_player_id"] = pass_args["player_id"]
    assert_domain_error("CURRENT_LEADER_CANNOT_PASS", lambda: validate_pass(**pass_args))
    pass_args["leader_player_id"] = None
    pass_args["is_already_passed"] = True
    assert_domain_error("PLAYER_PASSED", lambda: validate_pass(**pass_args))


def test_timer_reset_and_postgres_timestamp_requirements() -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    deadline = lot_deadline(now)
    assert deadline == now + timedelta(seconds=60)
    assert is_deadline_expired(deadline, now) is False
    assert is_deadline_expired(deadline, deadline) is True
    assert remaining_lot_milliseconds(deadline, now) == 60_000
    assert remaining_lot_milliseconds(deadline, deadline) == 0
    assert_domain_error(
        "INVALID_DATABASE_TIME",
        lambda: lot_deadline(datetime(2026, 1, 1)),
    )


def test_roster_size_and_form_uniqueness() -> None:
    roster = [f"pokemon-{number}" for number in range(ROSTER_SIZE - 1)]
    validate_roster_add(roster, "mega-charizard-x")
    assert is_roster_complete(roster) is False
    complete_roster = [f"pokemon-{number}" for number in range(ROSTER_SIZE)]
    assert is_roster_complete(complete_roster) is True
    assert is_roster_complete([*complete_roster[:-1], complete_roster[0]]) is False
    assert_domain_error("DUPLICATE_POKEMON", lambda: validate_roster_add(roster, roster[0]))
    assert_domain_error(
        "ROSTER_FULL",
        lambda: validate_roster_add([f"pokemon-{number}" for number in range(ROSTER_SIZE)], "x"),
    )
    assert_domain_error(
        "INVALID_ROSTER",
        lambda: validate_roster_add(["pikachu", "pikachu"], "raichu"),
    )


def test_award_preconditions_and_settlement_budget() -> None:
    player_id = uuid4()
    other_player_id = uuid4()
    args = {
        "lot_state": LotState.OPEN,
        "leader_player_id": player_id,
        "winner_player_id": player_id,
        "opening_bid": 10,
        "current_high_bid": 50,
        "award_amount": 50,
        "spent_credits": 950,
        "rosters": {
            player_id: ["pikachu"],
            other_player_id: ["raichu"],
        },
        "pokemon_id": "mega-charizard-x",
    }
    validate_award(**args)
    args["spent_credits"] = 951
    assert_domain_error("INSUFFICIENT_CREDITS", lambda: validate_award(**args))
    args["spent_credits"] = 0
    args["winner_player_id"] = uuid4()
    assert_domain_error("INVALID_AWARD", lambda: validate_award(**args))
    args["winner_player_id"] = player_id
    args["award_amount"] = 51
    assert_domain_error("INVALID_AWARD", lambda: validate_award(**args))
    args["award_amount"] = 50
    args["spent_credits"] = 0
    args["pokemon_id"] = "raichu"
    assert_domain_error("DUPLICATE_POKEMON", lambda: validate_award(**args))
    args["pokemon_id"] = "mega-charizard-x"
    args["current_high_bid"] = 5
    args["award_amount"] = 5
    assert_domain_error("INVALID_CURRENT_BID", lambda: validate_award(**args))


def test_global_roster_ownership_is_unique() -> None:
    assert_domain_error(
        "INVALID_ROSTER_OWNERSHIP",
        lambda: validate_pokemon_unowned((["pikachu"], ["pikachu"]), "raichu"),
    )


def test_idempotency_replay_fingerprint_contract() -> None:
    fingerprint = b"sha256:fingerprint"
    assert validate_idempotency_replay(None, fingerprint) is False
    assert validate_idempotency_replay(fingerprint, fingerprint) is True
    assert_domain_error(
        "IDEMPOTENCY_KEY_REUSED",
        lambda: validate_idempotency_replay(fingerprint, b"sha256:different"),
    )
    assert_domain_error(
        "INVALID_REQUEST_FINGERPRINT",
        lambda: validate_idempotency_replay(None, b""),
    )


def test_initial_pool_shuffle_is_seedable_and_preserves_input() -> None:
    entries = tuple(
        AuctionPoolEntry(
            valuation_version_id=1,
            dataset_version_id=1,
            ruleset="champions-md",
            formula_version="v1",
            pokemon_id=pokemon_id,
            valuation_status=ValuationStatus.VALUED,
            source_base_bid=25,
            opening_bid=25,
        )
        for pokemon_id in ("pikachu", "charizard", "mega-charizard-x", "bulbasaur")
    )
    first = shuffle_initial_pool(entries, Random(42))
    second = shuffle_initial_pool(entries, Random(42))
    assert first == second
    assert set(first) == set(entries)
    assert entries[0].pokemon_id == "pikachu"

    duplicate = (*entries, entries[0])
    assert_domain_error(
        "DUPLICATE_POKEMON",
        lambda: shuffle_initial_pool(duplicate, Random(42)),
    )
    mixed_snapshot = (
        entries[0],
        AuctionPoolEntry(
            valuation_version_id=2,
            dataset_version_id=1,
            ruleset="champions-md",
            formula_version="v1",
            pokemon_id="eevee",
            valuation_status=ValuationStatus.VALUED,
            source_base_bid=25,
            opening_bid=25,
        ),
    )
    assert_domain_error(
        "MIXED_VALUATION_SNAPSHOT",
        lambda: shuffle_initial_pool(mixed_snapshot, Random(42)),
    )


def test_arranged_pool_spreads_strength_species_and_types() -> None:
    types = ("fire", "water", "grass", "steel", "ghost", "fairy")
    entries = [
        AuctionPoolEntry(1, 1, "champions-md", "v1", f"mon-{i}", ValuationStatus.VALUED,
                         10 + 5 * (i % 29), 10)
        for i in range(200)
    ]
    profiles = {
        f"mon-{i}": LotProfile(species_id=f"species-{i // 2}", primary_type=types[i % 6])
        for i in range(200)
    }

    ordered = arrange_initial_pool(entries, profiles, Random(7))

    assert sorted(e.pokemon_id for e in ordered) == sorted(e.pokemon_id for e in entries)
    stars = {
        e.pokemon_id for e in sorted(entries, key=lambda e: -e.source_base_bid)[:30]
    }
    for start in range(0, 100, 20):
        assert any(e.pokemon_id in stars for e in ordered[start : start + 20])
    first = [profiles[e.pokemon_id] for e in ordered[:100]]
    assert all(a.species_id != b.species_id for a, b in zip(first, first[1:], strict=False))
    assert all(a.primary_type != b.primary_type for a, b in zip(first, first[1:], strict=False))
    assert ordered != arrange_initial_pool(entries, profiles, Random(8))


def test_error_body_keeps_null_fields_inside_the_snapshot() -> None:
    now = datetime.now(UTC)
    snapshot = AuctionSnapshotOut(
        auction_id=uuid4(), room_id=uuid4(), room_code="ABC234", status="ready",
        auction_revision=1, last_action_sequence=1,
        valuation={"dataset_version_id": 1, "valuation_version_id": 1,
                   "ruleset": "champions-md", "formula_version": "v1"},
        server_time=now, created_at=now, started_at=None, completed_at=None,
        completion_reason=None, participants=[], current_lot=None,
        pool_summary={"total_count": 0, "available_count": 0, "sold_count": 0,
                      "exhausted_count": 0, "retry_round": 0},
    )

    body = AuctionErrorOut(code="PLAYER_PASSED", message="x", snapshot=snapshot).to_body()

    assert "minimum_next_bid" not in body
    assert body["snapshot"]["current_lot"] is None
    assert body["snapshot"]["started_at"] is None
