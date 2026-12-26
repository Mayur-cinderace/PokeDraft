import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.ai.coordinator import run_ai_coordinator
from app.api.auction import auction_service_error_handler
from app.api.auction import router as auction_router
from app.api.battle import router as battle_router
from app.api.health import router as health_router
from app.api.pokemon import router as pokemon_router
from app.api.random_battle import router as random_battle_router
from app.api.room import room_service_error_handler
from app.api.room import router as room_router
from app.api.room_ws import router as room_websocket_router
from app.api.valuation import router as valuation_router
from app.core.config import settings
from app.core.database import engine
from app.services.auction import AuctionServiceError
from app.services.auction_reconciliation import run_auction_reconciliation
from app.services.room import RoomServiceError
from app.services.room_notifications import run_room_notification_listener
from app.services.room_reconciliation import run_room_reconciliation


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Run room reconciliation and dispose database resources on shutdown."""
    task = getattr(_app.state, "room_reconciliation_task", None)
    owns_task = task is None or task.done()
    stop_event: asyncio.Event | None = None
    if owns_task:
        stop_event = asyncio.Event()
        task = asyncio.create_task(
            run_room_reconciliation(stop_event),
            name="room-presence-reconciliation",
        )
        _app.state.room_reconciliation_task = task

    notification_task = getattr(_app.state, "room_notification_task", None)
    owns_notification_task = (
        notification_task is None or notification_task.done()
    )
    notification_stop_event: asyncio.Event | None = None
    if owns_notification_task:
        notification_stop_event = asyncio.Event()
        notification_task = asyncio.create_task(
            run_room_notification_listener(notification_stop_event),
            name="room-postgres-notifications",
        )
        _app.state.room_notification_task = notification_task

    auction_task = getattr(_app.state, "auction_reconciliation_task", None)
    owns_auction_task = auction_task is None or auction_task.done()
    auction_stop_event: asyncio.Event | None = None
    if owns_auction_task:
        auction_stop_event = asyncio.Event()
        auction_task = asyncio.create_task(
            run_auction_reconciliation(auction_stop_event),
            name="auction-deadline-reconciliation",
        )
        _app.state.auction_reconciliation_task = auction_task

    ai_stop_event = asyncio.Event()
    ai_task = (
        asyncio.create_task(run_ai_coordinator(ai_stop_event), name="ai-bidding")
        if settings.ai_bidding_enabled
        else None
    )

    try:
        yield
    finally:
        if ai_task is not None:
            ai_stop_event.set()
            await ai_task
        if owns_task and task is not None and stop_event is not None:
            stop_event.set()
            await task
            _app.state.room_reconciliation_task = None
        if (
            owns_notification_task
            and notification_task is not None
            and notification_stop_event is not None
        ):
            notification_stop_event.set()
            await notification_task
            _app.state.room_notification_task = None
        if (
            owns_auction_task
            and auction_task is not None
            and auction_stop_event is not None
        ):
            auction_stop_event.set()
            await auction_task
            _app.state.auction_reconciliation_task = None
        await engine.dispose()


app = FastAPI(
    title="PokéDraft API",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)

app.include_router(health_router, prefix="/api")
app.include_router(pokemon_router, prefix="/api")
app.include_router(valuation_router, prefix="/api")
app.include_router(room_router, prefix="/api")
app.include_router(auction_router, prefix="/api")
app.include_router(battle_router, prefix="/api")
app.include_router(random_battle_router, prefix="/api")
app.include_router(room_websocket_router, prefix="/api")
app.add_exception_handler(RoomServiceError, room_service_error_handler)
app.add_exception_handler(AuctionServiceError, auction_service_error_handler)
