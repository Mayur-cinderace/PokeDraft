from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from random import Random, SystemRandom
from uuid import UUID

STARTING_CREDITS = 1000
ROSTER_SIZE = 10
MINIMUM_BID_INCREMENT = 5
BID_PRESETS = (5, 10, 25)
LOT_DURATION_SECONDS = 60
MAX_LOT_ATTEMPTS = 3
OPENING_BID_FLOOR = 10
OPENING_BID_CEILING = 150
AUCTION_RULESET = "champions-md"


class AuctionDomainError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class AuctionState(StrEnum):
    READY = "ready"
    RUNNING = "running"
    AWAITING_PLAYERS = "awaiting_players"
    AWAITING_AI = "awaiting_ai"
    COMPLETED = "completed"
    INCOMPLETE = "incomplete"


class LotState(StrEnum):
    QUEUED = "queued"
    OPEN = "open"
    AWARDED = "awarded"
    UNSOLD = "unsold"
    VOIDED = "voided"


class ValuationStatus(StrEnum):
    VALUED = "valued"
    INSUFFICIENT_DATA = "insufficient_data"


@dataclass(frozen=True, slots=True)
class AuctionPoolEntry:
    valuation_version_id: int
    dataset_version_id: int
    ruleset: str
    formula_version: str
    pokemon_id: str
    valuation_status: ValuationStatus
    source_base_bid: int | None
    opening_bid: int


@dataclass(frozen=True, slots=True)
class PassResult:
    passed_at_bid_sequence: int
    deadline_at: datetime


_AUCTION_TRANSITIONS: dict[AuctionState, frozenset[AuctionState]] = {
    AuctionState.READY: frozenset(
        {
            AuctionState.RUNNING,
            AuctionState.INCOMPLETE,
        }
    ),
    AuctionState.RUNNING: frozenset(
        {
            AuctionState.AWAITING_PLAYERS,
            AuctionState.AWAITING_AI,
            AuctionState.COMPLETED,
            AuctionState.INCOMPLETE,
        }
    ),
    AuctionState.AWAITING_PLAYERS: frozenset(
        {
            AuctionState.RUNNING,
            AuctionState.INCOMPLETE,
        }
    ),
    AuctionState.AWAITING_AI: frozenset(
        {
            AuctionState.RUNNING,  # Feature 6: hand-off to the AI execution phase
            AuctionState.INCOMPLETE,
        }
    ),
    AuctionState.COMPLETED: frozenset(),
    AuctionState.INCOMPLETE: frozenset(),
}

_LOT_TRANSITIONS: dict[LotState, frozenset[LotState]] = {
    LotState.QUEUED: frozenset({LotState.OPEN}),
    LotState.OPEN: frozenset(
        {
            LotState.AWARDED,
            LotState.UNSOLD,
            LotState.VOIDED,
        }
    ),
    LotState.AWARDED: frozenset(),
    LotState.UNSOLD: frozenset(),
    LotState.VOIDED: frozenset(),
}


def _enum_value(enum_type: type[StrEnum], value: str | StrEnum, code: str) -> StrEnum:
    try:
        return enum_type(value)
    except (TypeError, ValueError) as exc:
        raise AuctionDomainError(code, f"Unsupported state: {value!r}.") from exc


def validate_auction_transition(
    current: AuctionState | str,
    target: AuctionState | str,
) -> None:
    current_state = _enum_value(AuctionState, current, "INVALID_AUCTION_STATE")
    target_state = _enum_value(AuctionState, target, "INVALID_AUCTION_STATE")
    if current_state == target_state:
        return
    if target_state not in _AUCTION_TRANSITIONS[current_state]:
        raise AuctionDomainError(
            "INVALID_AUCTION_TRANSITION",
            f"Auction cannot transition from {current_state} to {target_state}.",
        )


def validate_lot_transition(current: LotState | str, target: LotState | str) -> None:
    current_state = _enum_value(LotState, current, "INVALID_LOT_STATE")
    target_state = _enum_value(LotState, target, "INVALID_LOT_STATE")
    if current_state == target_state:
        return
    if target_state not in _LOT_TRANSITIONS[current_state]:
        raise AuctionDomainError(
            "INVALID_LOT_TRANSITION",
            f"Lot cannot transition from {current_state} to {target_state}.",
        )


def next_lot_attempt(previous_attempt: int) -> int:
    if type(previous_attempt) is not int or not 0 <= previous_attempt <= MAX_LOT_ATTEMPTS:
        raise AuctionDomainError("INVALID_ATTEMPT_NUMBER", "Lot attempt number is invalid.")
    if previous_attempt == MAX_LOT_ATTEMPTS:
        raise AuctionDomainError("REAUCTION_LIMIT_REACHED", "No more attempts are permitted.")
    return previous_attempt + 1


def may_reauction(attempt_no: int) -> bool:
    if type(attempt_no) is not int or not 1 <= attempt_no <= MAX_LOT_ATTEMPTS:
        raise AuctionDomainError("INVALID_ATTEMPT_NUMBER", "Lot attempt number is invalid.")
    return attempt_no < MAX_LOT_ATTEMPTS


def validate_opening_bid(opening_bid: int) -> None:
    if (
        type(opening_bid) is not int
        or not OPENING_BID_FLOOR <= opening_bid <= OPENING_BID_CEILING
        or opening_bid % MINIMUM_BID_INCREMENT != 0
    ):
        raise AuctionDomainError(
            "INVALID_OPENING_BID",
            "Opening bid must be a multiple of five from 10 through 150 credits.",
        )


def opening_bid_from_valuation(status: str, base_bid: int | None) -> int:
    try:
        valuation_status = ValuationStatus(status)
    except (TypeError, ValueError) as exc:
        raise AuctionDomainError(
            "INVALID_VALUATION_STATUS",
            "Valuation status is not supported by the auction.",
        ) from exc

    if valuation_status == ValuationStatus.INSUFFICIENT_DATA:
        if base_bid is not None:
            raise AuctionDomainError(
                "INVALID_VALUATION",
                "Insufficient-data valuations must not contain a base bid.",
            )
        return OPENING_BID_FLOOR

    if base_bid is None:
        raise AuctionDomainError(
            "INVALID_VALUATION",
            "Valued Pokémon must contain a base bid.",
        )
    validate_opening_bid(base_bid)
    return base_bid


def minimum_next_bid(opening_bid: int, current_high_bid: int | None) -> int:
    validate_opening_bid(opening_bid)
    if current_high_bid is None:
        return opening_bid
    if (
        type(current_high_bid) is not int
        or current_high_bid < opening_bid
        or current_high_bid > STARTING_CREDITS
        or current_high_bid % MINIMUM_BID_INCREMENT != 0
    ):
        raise AuctionDomainError("INVALID_CURRENT_BID", "Current high bid is invalid.")
    return current_high_bid + MINIMUM_BID_INCREMENT


def bid_preset_amounts(
    opening_bid: int,
    current_high_bid: int | None,
) -> dict[int, int]:
    validate_opening_bid(opening_bid)
    reference_bid = opening_bid if current_high_bid is None else current_high_bid
    if current_high_bid is not None:
        minimum_next_bid(opening_bid, current_high_bid)
    return {increment: reference_bid + increment for increment in BID_PRESETS}


def calculate_available_credits(
    spent_credits: int,
    reserved_credits: int = 0,
) -> int:
    if (
        type(spent_credits) is not int
        or type(reserved_credits) is not int
        or spent_credits < 0
        or reserved_credits < 0
        or spent_credits + reserved_credits > STARTING_CREDITS
    ):
        raise AuctionDomainError("INVALID_BUDGET", "Budget values are inconsistent.")
    return STARTING_CREDITS - spent_credits - reserved_credits


def maximum_bid(available_credits: int, roster_count: int) -> int:
    if (
        type(available_credits) is not int
        or available_credits < 0
        or available_credits > STARTING_CREDITS
        or type(roster_count) is not int
        or not 0 <= roster_count <= ROSTER_SIZE
    ):
        raise AuctionDomainError("INVALID_BUDGET", "Budget or roster values are inconsistent.")
    if roster_count == ROSTER_SIZE:
        return 0
    completion_reserve = OPENING_BID_FLOOR * (ROSTER_SIZE - roster_count - 1)
    return max(0, available_credits - completion_reserve)


def validate_budget(
    amount: int,
    spent_credits: int,
    reserved_credits: int = 0,
) -> None:
    available = calculate_available_credits(spent_credits, reserved_credits)
    if type(amount) is not int or amount <= 0:
        raise AuctionDomainError("INVALID_BID_AMOUNT", "Bid amount must be a positive integer.")
    if amount > available:
        raise AuctionDomainError(
            "INSUFFICIENT_CREDITS",
            "The player does not have enough available credits.",
        )


def validate_roster_add(roster: Sequence[str], pokemon_id: str) -> None:
    if not isinstance(pokemon_id, str) or not pokemon_id:
        raise AuctionDomainError("INVALID_POKEMON_ID", "Pokémon form ID is required.")
    if len(roster) >= ROSTER_SIZE:
        raise AuctionDomainError("ROSTER_FULL", "The player's roster already has ten Pokémon.")
    if len(set(roster)) != len(roster):
        raise AuctionDomainError("INVALID_ROSTER", "The existing roster contains duplicates.")
    if pokemon_id in roster:
        raise AuctionDomainError(
            "DUPLICATE_POKEMON",
            "A Pokémon form can be owned only once in an auction.",
        )


def is_roster_complete(roster: Sequence[str]) -> bool:
    return (
        len(roster) == ROSTER_SIZE
        and all(isinstance(pokemon_id, str) and pokemon_id for pokemon_id in roster)
        and len(set(roster)) == ROSTER_SIZE
    )


def validate_pokemon_unowned(
    rosters: Iterable[Sequence[str]],
    pokemon_id: str,
) -> None:
    ownership: set[str] = set()
    for roster in rosters:
        for owned_pokemon_id in roster:
            if owned_pokemon_id in ownership:
                raise AuctionDomainError(
                    "INVALID_ROSTER_OWNERSHIP",
                    "A Pokémon form is already present in multiple roster entries.",
                )
            ownership.add(owned_pokemon_id)
    if pokemon_id in ownership:
        raise AuctionDomainError(
            "DUPLICATE_POKEMON",
            "A Pokémon form can be owned only once in an auction.",
        )


def validate_award(
    *,
    lot_state: LotState | str,
    leader_player_id: UUID | None,
    winner_player_id: UUID,
    opening_bid: int,
    current_high_bid: int | None,
    award_amount: int,
    spent_credits: int,
    rosters: Mapping[UUID, Sequence[str]],
    pokemon_id: str,
) -> None:
    state = _enum_value(LotState, lot_state, "INVALID_LOT_STATE")
    if state != LotState.OPEN:
        raise AuctionDomainError("LOT_NOT_OPEN", "Only an open lot can be awarded.")
    if leader_player_id is None or winner_player_id != leader_player_id:
        raise AuctionDomainError("INVALID_AWARD", "The award must go to the current leader.")
    if current_high_bid is None or award_amount != current_high_bid:
        raise AuctionDomainError("INVALID_AWARD", "Award amount must equal the current high bid.")
    minimum_next_bid(opening_bid, current_high_bid)
    if (
        type(award_amount) is not int
        or award_amount <= 0
        or award_amount % MINIMUM_BID_INCREMENT != 0
    ):
        raise AuctionDomainError("INVALID_AWARD", "Award amount must be a valid bid.")
    validate_budget(award_amount, spent_credits)
    validate_pokemon_unowned(rosters.values(), pokemon_id)
    validate_roster_add(rosters.get(winner_player_id, ()), pokemon_id)


def _validate_database_time(value: datetime) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise AuctionDomainError(
            "INVALID_DATABASE_TIME",
            "Auction deadlines require a timezone-aware database timestamp.",
        )


def lot_deadline(database_now: datetime) -> datetime:
    _validate_database_time(database_now)
    return database_now + timedelta(seconds=LOT_DURATION_SECONDS)


def is_deadline_expired(deadline_at: datetime, database_now: datetime) -> bool:
    _validate_database_time(deadline_at)
    _validate_database_time(database_now)
    return database_now >= deadline_at


def remaining_lot_milliseconds(deadline_at: datetime, database_now: datetime) -> int:
    _validate_database_time(deadline_at)
    _validate_database_time(database_now)
    remaining = (deadline_at - database_now).total_seconds()
    return max(0, int(remaining * 1000))


def is_player_passed(
    passed_at_bid_sequence: int | None,
    current_bid_sequence: int,
) -> bool:
    if (
        type(current_bid_sequence) is not int
        or current_bid_sequence < 0
        or (
            passed_at_bid_sequence is not None
            and (type(passed_at_bid_sequence) is not int or passed_at_bid_sequence < 0)
        )
    ):
        raise AuctionDomainError("INVALID_BID_SEQUENCE", "Bid sequence is invalid.")
    return passed_at_bid_sequence is not None and current_bid_sequence <= passed_at_bid_sequence


def record_pass(current_bid_sequence: int, deadline_at: datetime) -> PassResult:
    if type(current_bid_sequence) is not int or current_bid_sequence < 0:
        raise AuctionDomainError("INVALID_BID_SEQUENCE", "Bid sequence is invalid.")
    _validate_database_time(deadline_at)
    return PassResult(
        passed_at_bid_sequence=current_bid_sequence,
        deadline_at=deadline_at,
    )


def validate_idempotency_replay(
    stored_request_fingerprint: bytes | None,
    submitted_request_fingerprint: bytes,
) -> bool:
    if not isinstance(submitted_request_fingerprint, bytes) or not submitted_request_fingerprint:
        raise AuctionDomainError("INVALID_REQUEST_FINGERPRINT", "Request fingerprint is invalid.")
    if stored_request_fingerprint is None:
        return False
    if not isinstance(stored_request_fingerprint, bytes) or not stored_request_fingerprint:
        raise AuctionDomainError("INVALID_REQUEST_FINGERPRINT", "Stored fingerprint is invalid.")
    if stored_request_fingerprint != submitted_request_fingerprint:
        raise AuctionDomainError(
            "IDEMPOTENCY_KEY_REUSED",
            "The idempotency key was already used for a different request.",
        )
    return True


def validate_bid(
    *,
    auction_state: AuctionState | str,
    lot_state: LotState | str,
    expected_auction_revision: int,
    current_auction_revision: int,
    lot_id: UUID,
    current_lot_id: UUID,
    player_id: UUID,
    leader_player_id: UUID | None,
    amount: int,
    opening_bid: int,
    current_high_bid: int | None,
    spent_credits: int,
    reserved_credits: int,
    roster_count: int,
    is_human: bool,
    is_connected: bool,
    is_passed: bool,
    deadline_at: datetime,
    database_now: datetime,
    trusted_ai: bool = False,
) -> None:
    if _enum_value(AuctionState, auction_state, "INVALID_AUCTION_STATE") != AuctionState.RUNNING:
        raise AuctionDomainError("AUCTION_NOT_RUNNING", "Auction is not accepting bids.")
    if _enum_value(LotState, lot_state, "INVALID_LOT_STATE") != LotState.OPEN:
        raise AuctionDomainError("LOT_NOT_OPEN", "Lot is not open for bids.")
    if lot_id != current_lot_id:
        raise AuctionDomainError("LOT_NOT_CURRENT", "Bid does not target the current lot.")
    if is_deadline_expired(deadline_at, database_now):
        raise AuctionDomainError("LOT_EXPIRED", "The lot deadline has passed.")
    if (
        type(expected_auction_revision) is not int
        or type(current_auction_revision) is not int
        or expected_auction_revision != current_auction_revision
    ):
        raise AuctionDomainError(
            "AUCTION_REVISION_CONFLICT",
            "Auction state changed; fetch the latest snapshot.",
        )
    if not is_human and not trusted_ai:
        raise AuctionDomainError("AI_CANNOT_BID", "AI participants cannot bid through this path.")
    if not is_connected and not (trusted_ai and not is_human):
        raise AuctionDomainError("PLAYER_NOT_CONNECTED", "Player must be connected to bid.")
    if leader_player_id == player_id:
        raise AuctionDomainError(
            "CURRENT_LEADER_CANNOT_BID",
            "The current leader cannot bid against their own bid.",
        )
    if is_passed:
        raise AuctionDomainError("PLAYER_PASSED", "Another player must bid before re-entry.")
    if type(roster_count) is not int or not 0 <= roster_count <= ROSTER_SIZE:
        raise AuctionDomainError("INVALID_ROSTER", "The player's roster count is invalid.")
    if roster_count == ROSTER_SIZE:
        raise AuctionDomainError("ROSTER_FULL", "The player's roster already has ten Pokémon.")

    validate_opening_bid(opening_bid)
    if type(amount) is not int or amount <= 0:
        raise AuctionDomainError("INVALID_BID_AMOUNT", "Bid amount must be a positive integer.")
    if amount % MINIMUM_BID_INCREMENT != 0:
        raise AuctionDomainError(
            "BID_NOT_MULTIPLE_OF_5",
            "Bid amount must be a multiple of five credits.",
        )
    if amount < minimum_next_bid(opening_bid, current_high_bid):
        raise AuctionDomainError("BID_TOO_LOW", "Bid is below the minimum accepted amount.")
    available = calculate_available_credits(spent_credits, reserved_credits)
    if amount > maximum_bid(available, roster_count):
        raise AuctionDomainError(
            "INSUFFICIENT_CREDITS",
            "The bid would leave too few credits to complete the roster.",
        )


def validate_pass(
    *,
    auction_state: AuctionState | str,
    lot_state: LotState | str,
    expected_auction_revision: int,
    current_auction_revision: int,
    lot_id: UUID,
    current_lot_id: UUID,
    player_id: UUID,
    leader_player_id: UUID | None,
    is_human: bool,
    is_connected: bool,
    is_already_passed: bool,
    deadline_at: datetime,
    database_now: datetime,
    trusted_ai: bool = False,
) -> None:
    if _enum_value(AuctionState, auction_state, "INVALID_AUCTION_STATE") != AuctionState.RUNNING:
        raise AuctionDomainError("AUCTION_NOT_RUNNING", "Auction is not accepting PASS actions.")
    if _enum_value(LotState, lot_state, "INVALID_LOT_STATE") != LotState.OPEN:
        raise AuctionDomainError("LOT_NOT_OPEN", "Lot is not open.")
    if lot_id != current_lot_id:
        raise AuctionDomainError("LOT_NOT_CURRENT", "PASS does not target the current lot.")
    if is_deadline_expired(deadline_at, database_now):
        raise AuctionDomainError("LOT_EXPIRED", "The lot deadline has passed.")
    if (
        type(expected_auction_revision) is not int
        or type(current_auction_revision) is not int
        or expected_auction_revision != current_auction_revision
    ):
        raise AuctionDomainError(
            "AUCTION_REVISION_CONFLICT",
            "Auction state changed; fetch the latest snapshot.",
        )
    if not is_human and not trusted_ai:
        raise AuctionDomainError("AI_CANNOT_BID", "AI participants cannot PASS through this path.")
    if not is_connected and not (trusted_ai and not is_human):
        raise AuctionDomainError("PLAYER_NOT_CONNECTED", "Player must be connected to PASS.")
    if leader_player_id == player_id:
        raise AuctionDomainError(
            "CURRENT_LEADER_CANNOT_PASS",
            "The current leader cannot PASS.",
        )
    if is_already_passed:
        raise AuctionDomainError("PLAYER_PASSED", "Player has already passed this lot.")


# Share of the pool, strongest first, that counts as a headline or mid-tier lot.
STAR_TIER_SHARE = 0.15
STRONG_TIER_SHARE = 0.30
SPECIES_SPACING = 12
TYPE_SPACING = 2
SPACING_LOOKAHEAD = 15


@dataclass(frozen=True, slots=True)
class LotProfile:
    species_id: str
    primary_type: str
    base_stat_total: int = 0


def lot_strength(entry: AuctionPoolEntry, profile: LotProfile | None) -> float:
    """Roughly 0..1. Most forms have no valuation, so base stats fill the gap."""
    valued = (entry.source_base_bid or 0) / OPENING_BID_CEILING
    stats = ((profile.base_stat_total if profile else 0) - 300) / 400
    return max(valued, stats)


def arrange_initial_pool(
    entries: Iterable[AuctionPoolEntry],
    profiles: Mapping[str, LotProfile],
    rng: Random | None = None,
) -> tuple[AuctionPoolEntry, ...]:
    """Random draft order that still makes for a good auction.

    * Strength tiers (valuation or base stats) are spread evenly, so stars do not bunch up
      or all disappear while budgets are full.
    * Forms of one species (Charizard and its Megas) are kept far apart.
    * The same primary type does not come up in quick succession.

    The last two are preferences: when no candidate nearby satisfies them, the
    next lot is taken as it is.
    """
    rng = rng or SystemRandom()
    pool = list(shuffle_initial_pool(entries, rng))
    if not pool:
        return ()

    # The shuffle above already randomised ties; the sort is stable.
    ranked = sorted(pool, key=lambda e: -lot_strength(e, profiles.get(e.pokemon_id)))
    stars = max(1, round(len(ranked) * STAR_TIER_SHARE))
    strong = round(len(ranked) * STRONG_TIER_SHARE)
    tiers = (ranked[:stars], ranked[stars : stars + strong], ranked[stars + strong :])

    positioned: list[tuple[float, AuctionPoolEntry]] = []
    for tier in tiers:
        members = list(tier)
        rng.shuffle(members)
        offset = rng.random()
        positioned.extend(
            ((index + offset) / len(members), entry) for index, entry in enumerate(members)
        )
    queue = [entry for _, entry in sorted(positioned, key=lambda item: item[0])]

    ordered: list[AuctionPoolEntry] = []
    recent: list[LotProfile] = []
    while queue:
        choice = 0
        best = 3
        for index, candidate in enumerate(queue[:SPACING_LOOKAHEAD]):
            profile = profiles.get(candidate.pokemon_id)
            if profile is None:
                penalty = 0
            elif any(p.species_id == profile.species_id for p in recent[-SPECIES_SPACING:]):
                penalty = 2
            elif any(p.primary_type == profile.primary_type for p in recent[-TYPE_SPACING:]):
                penalty = 1
            else:
                penalty = 0
            if penalty < best:
                choice, best = index, penalty
            if best == 0:
                break
        entry = queue.pop(choice)
        ordered.append(entry)
        if entry.pokemon_id in profiles:
            recent.append(profiles[entry.pokemon_id])
    return tuple(ordered)


def shuffle_initial_pool(
    entries: Iterable[AuctionPoolEntry],
    rng: Random | None = None,
) -> tuple[AuctionPoolEntry, ...]:
    pool = tuple(entries)
    if pool:
        pinned_snapshot = (
            pool[0].valuation_version_id,
            pool[0].dataset_version_id,
            pool[0].ruleset,
            pool[0].formula_version,
        )
        if any(
            (
                entry.valuation_version_id,
                entry.dataset_version_id,
                entry.ruleset,
                entry.formula_version,
            )
            != pinned_snapshot
            for entry in pool[1:]
        ):
            raise AuctionDomainError(
                "MIXED_VALUATION_SNAPSHOT",
                "Pool entries must belong to one pinned valuation snapshot.",
            )
    pokemon_ids = [entry.pokemon_id for entry in pool]
    if any(not pokemon_id for pokemon_id in pokemon_ids):
        raise AuctionDomainError("INVALID_POKEMON_ID", "Pool entries require Pokémon form IDs.")
    if len(set(pokemon_ids)) != len(pokemon_ids):
        raise AuctionDomainError(
            "DUPLICATE_POKEMON",
            "The pool must contain one entry per Pokémon form ID.",
        )
    shuffled = list(pool)
    (rng or SystemRandom()).shuffle(shuffled)
    return tuple(shuffled)
