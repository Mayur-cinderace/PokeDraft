import asyncio
import logging
from datetime import datetime

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.services.room import RoomService, RoomServiceError

logger = logging.getLogger(__name__)


async def reconcile_room_grace(
    db: AsyncSession,
    now: datetime | None = None,
) -> int:
    """Reconcile grace expiries through the PostgreSQL-authoritative room service."""
    return await RoomService(db).reconcile_grace(now)


async def reconcile_room_presence(db: AsyncSession) -> int:
    """Expire stale PostgreSQL presence leases and transition affected players."""
    return await RoomService(db).reconcile_presence_sessions()


async def run_room_reconciliation(stop_event: asyncio.Event) -> None:
    """Run database-backed presence and grace reconciliation until shutdown."""
    while not stop_event.is_set():
        try:
            async with AsyncSessionLocal() as db:
                service = RoomService(db)
                await service.reconcile_presence_sessions()
                await service.reconcile_grace()
        except SQLAlchemyError as exc:
            logger.warning(
                "Room reconciliation database operation failed (%s)",
                type(exc).__name__,
            )
        except RoomServiceError as exc:
            logger.error("Room reconciliation failed (%s)", exc.code)

        try:
            await asyncio.wait_for(
                stop_event.wait(),
                timeout=settings.room_reconciliation_interval_seconds,
            )
        except TimeoutError:
            continue
