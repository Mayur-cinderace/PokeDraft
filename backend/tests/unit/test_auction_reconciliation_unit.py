import asyncio
from uuid import uuid4

import pytest
from sqlalchemy.exc import DBAPIError

import app.main as main_module
from app.core.config import Settings
from app.services.auction_reconciliation import (
    LedgerAuditRow,
    LotAuditRow,
    ParticipantAuditRow,
    RosterAuditRow,
    audit_auction_state,
    is_retryable_database_error,
    retry_database_operation,
)


def test_valid_auction_passes_reconciliation() -> None:
    auction_id = uuid4()
    player_id = uuid4()
    awarded_lot_id = uuid4()
    open_lot_id = uuid4()

    issues = audit_auction_state(
        auction_id=auction_id,
        status="running",
        room_status="initialized",
        lots=[
            LotAuditRow(
                awarded_lot_id,
                "awarded",
                "pokemon-1",
                player_id,
                100,
                False,
                None,
            ),
            LotAuditRow(
                open_lot_id,
                "open",
                "pokemon-2",
                None,
                None,
                True,
                None,
            ),
        ],
        rosters=[RosterAuditRow(awarded_lot_id, "pokemon-1", player_id, 100)],
        ledger=[
            LedgerAuditRow(None, player_id, "grant", 1000),
            LedgerAuditRow(awarded_lot_id, player_id, "purchase", -100),
        ],
        participants=[ParticipantAuditRow(player_id, 1000, 100, 1)],
        pool_attempt_counts=[1, 0],
    )

    assert issues == []


def test_reconciliation_reports_missing_roster_and_ledger_mismatch() -> None:
    auction_id = uuid4()
    player_id = uuid4()
    lot_id = uuid4()
    issues = audit_auction_state(
        auction_id=auction_id,
        status="completed",
        room_status="initialized",
        lots=[
            LotAuditRow(
                lot_id,
                "awarded",
                "pokemon-1",
                player_id,
                100,
                False,
                None,
            )
        ],
        rosters=[],
        ledger=[LedgerAuditRow(None, player_id, "grant", 1000)],
        participants=[ParticipantAuditRow(player_id, 1000, 100, 1)],
        pool_attempt_counts=[1],
    )

    codes = {issue.code for issue in issues}
    assert "awarded_lot_roster_count_mismatch" in codes
    assert "awarded_lot_purchase_count_mismatch" in codes
    assert "participant_spending_ledger_mismatch" in codes
    assert "participant_roster_count_mismatch" in codes


def test_reconciliation_reports_multiple_open_lots_and_unsafe_records() -> None:
    auction_id = uuid4()
    player_id = uuid4()
    first_lot_id = uuid4()
    second_lot_id = uuid4()
    issues = audit_auction_state(
        auction_id=auction_id,
        status="running",
        room_status="initialized",
        lots=[
            LotAuditRow(first_lot_id, "open", "pokemon-1", None, None, True, None),
            LotAuditRow(second_lot_id, "open", "pokemon-2", None, None, True, None),
        ],
        rosters=[
            RosterAuditRow(uuid4(), "pokemon-3", player_id, 25),
            RosterAuditRow(uuid4(), "pokemon-3", player_id, 25),
        ],
        ledger=[
            LedgerAuditRow(None, player_id, "grant", 1000),
            LedgerAuditRow(uuid4(), player_id, "purchase", -25),
        ],
        participants=[ParticipantAuditRow(player_id, 1000, 25, 0)],
        pool_attempt_counts=[4],
    )

    codes = {issue.code for issue in issues}
    assert "multiple_open_lots" in codes
    assert "duplicate_pokemon_roster_entry" in codes
    assert "purchase_references_missing_lot" in codes
    assert "pool_attempt_count_out_of_bounds" in codes


def test_reconciliation_reports_closed_room_with_active_auction() -> None:
    issues = audit_auction_state(
        auction_id=uuid4(),
        status="running",
        room_status="closed",
        lots=[],
        rosters=[],
        ledger=[],
        participants=[],
        pool_attempt_counts=[],
    )

    assert [issue.code for issue in issues] == [
        "active_auction_in_closed_room",
        "running_without_exactly_one_open_lot",
    ]


def test_suspended_auction_keeps_persisted_remaining_time() -> None:
    issues = audit_auction_state(
        auction_id=uuid4(),
        status="awaiting_players",
        room_status="initialized",
        lots=[
            LotAuditRow(
                uuid4(),
                "open",
                "pokemon-1",
                None,
                None,
                False,
                12_500,
            )
        ],
        rosters=[],
        ledger=[],
        participants=[],
        pool_attempt_counts=[],
    )

    assert issues == []


def test_only_transient_database_errors_are_retryable() -> None:
    class PostgresFailure(Exception):
        sqlstate = "40001"

    transient = DBAPIError("SELECT 1", {}, PostgresFailure(), False)

    class ConstraintFailure(Exception):
        sqlstate = "23505"

    nontransient = DBAPIError("INSERT", {}, ConstraintFailure(), False)
    assert is_retryable_database_error(transient)
    assert not is_retryable_database_error(nontransient)


@pytest.mark.asyncio
async def test_retry_uses_bounded_exponential_backoff() -> None:
    calls = 0
    delays: list[float] = []

    class PostgresFailure(Exception):
        sqlstate = "40001"

    async def operation() -> str:
        nonlocal calls
        calls += 1
        if calls < 3:
            raise DBAPIError("SELECT 1", {}, PostgresFailure(), False)
        return "ok"

    async def record_sleep(delay: float) -> None:
        delays.append(delay)

    result = await retry_database_operation(
        operation,
        attempts=3,
        backoff_seconds=0.1,
        sleep=record_sleep,
    )

    assert result == "ok"
    assert calls == 3
    assert delays == [0.1, 0.2]


@pytest.mark.asyncio
async def test_nontransient_database_error_is_not_retried() -> None:
    calls = 0

    class ConstraintFailure(Exception):
        sqlstate = "23505"

    async def operation() -> None:
        nonlocal calls
        calls += 1
        raise DBAPIError("INSERT", {}, ConstraintFailure(), False)

    async def unexpected_sleep(delay: float) -> None:
        assert delay >= 0
        pytest.fail("nontransient errors must not be retried")

    with pytest.raises(DBAPIError):
        await retry_database_operation(
            operation,
            attempts=3,
            sleep=unexpected_sleep,
        )
    assert calls == 1


def test_auction_worker_settings_are_validated() -> None:
    settings = Settings(_env_file=None)
    assert settings.auction_worker_interval_seconds == 1
    assert settings.auction_worker_batch_size == 50
    assert settings.auction_worker_retry_attempts == 3
    assert settings.auction_worker_retry_backoff_seconds == 0.25
    assert settings.auction_audit_interval_seconds == 30


@pytest.mark.asyncio
async def test_lifespan_starts_and_stops_one_auction_reconciler(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started = asyncio.Event()
    stopped = asyncio.Event()
    calls = 0

    async def fake_worker(stop_event: asyncio.Event) -> None:
        nonlocal calls
        calls += 1
        started.set()
        try:
            await stop_event.wait()
        finally:
            stopped.set()

    async def fake_room_worker(stop_event: asyncio.Event) -> None:
        await stop_event.wait()

    async def fake_listener(stop_event: asyncio.Event) -> None:
        await stop_event.wait()

    async def fake_dispose(engine) -> None:
        assert engine is main_module.engine
        return None

    monkeypatch.setattr(main_module, "run_auction_reconciliation", fake_worker)
    monkeypatch.setattr(main_module, "run_room_reconciliation", fake_room_worker)
    monkeypatch.setattr(main_module, "run_room_notification_listener", fake_listener)
    monkeypatch.setattr(type(main_module.engine), "dispose", fake_dispose)

    async with main_module.lifespan(main_module.app):
        task = main_module.app.state.auction_reconciliation_task
        await started.wait()
        async with main_module.lifespan(main_module.app):
            assert main_module.app.state.auction_reconciliation_task is task
            assert calls == 1

    assert task.done()
    assert stopped.is_set()
    assert main_module.app.state.auction_reconciliation_task is None
