import asyncio

import pytest

import app.main as main_module


@pytest.mark.asyncio
async def test_lifespan_starts_one_reconciler_and_stops_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started = asyncio.Event()
    stopped = asyncio.Event()
    notification_started = asyncio.Event()
    notification_stopped = asyncio.Event()
    auction_started = asyncio.Event()
    auction_stopped = asyncio.Event()
    calls = 0
    notification_calls = 0
    auction_calls = 0

    async def fake_reconciler(stop_event: asyncio.Event) -> None:
        nonlocal calls
        calls += 1
        started.set()
        try:
            await stop_event.wait()
        finally:
            stopped.set()

    async def fake_dispose(_engine) -> None:
        return None

    async def fake_listener(stop_event: asyncio.Event) -> None:
        nonlocal notification_calls
        notification_calls += 1
        notification_started.set()
        try:
            await stop_event.wait()
        finally:
            notification_stopped.set()

    async def fake_auction_worker(stop_event: asyncio.Event) -> None:
        nonlocal auction_calls
        auction_calls += 1
        auction_started.set()
        try:
            await stop_event.wait()
        finally:
            auction_stopped.set()

    monkeypatch.setattr(main_module, "run_room_reconciliation", fake_reconciler)
    monkeypatch.setattr(main_module, "run_room_notification_listener", fake_listener)
    monkeypatch.setattr(
        main_module,
        "run_auction_reconciliation",
        fake_auction_worker,
    )
    monkeypatch.setattr(type(main_module.engine), "dispose", fake_dispose)

    async with main_module.lifespan(main_module.app):
        task = main_module.app.state.room_reconciliation_task
        notification_task = main_module.app.state.room_notification_task
        auction_task = main_module.app.state.auction_reconciliation_task
        await started.wait()
        await notification_started.wait()
        await auction_started.wait()
        async with main_module.lifespan(main_module.app):
            assert main_module.app.state.room_reconciliation_task is task
            assert main_module.app.state.room_notification_task is notification_task
            assert main_module.app.state.auction_reconciliation_task is auction_task
            assert calls == 1
            assert notification_calls == 1
            assert auction_calls == 1
        assert not task.done()
        assert not notification_task.done()
        assert not auction_task.done()

    assert task.done()
    assert stopped.is_set()
    assert notification_task.done()
    assert notification_stopped.is_set()
    assert auction_task.done()
    assert auction_stopped.is_set()
    assert main_module.app.state.room_reconciliation_task is None
    assert main_module.app.state.room_notification_task is None
    assert main_module.app.state.auction_reconciliation_task is None
