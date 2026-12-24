import asyncio
import json
import logging
from uuid import UUID

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.schemas.room import WebSocketAuthenticateMessage
from app.services.room import (
    RoomDomainError,
    RoomService,
    RoomServiceError,
    normalize_room_code,
)
from app.services.room_notifications import room_connection_hub

logger = logging.getLogger(__name__)
router = APIRouter()

_AUTHENTICATION_ERROR_CODES = {
    "INVALID_REQUEST",
    "INVALID_ROOM_CODE",
    "ROOM_NOT_FOUND",
    "ROOM_CLOSED",
    "INVALID_RECONNECT_CREDENTIAL",
    "RECONNECT_EXPIRED",
    "WEBSOCKET_TICKET_INVALID",
    "WEBSOCKET_TICKET_ROOM_MISMATCH",
    "WEBSOCKET_TICKET_PLAYER_MISMATCH",
    "WEBSOCKET_TICKET_SESSION_MISMATCH",
    "WEBSOCKET_TICKET_CONSUMED",
    "WEBSOCKET_TICKET_EXPIRED",
    "WEBSOCKET_SESSION_ACTIVE",
    "PLAYER_NOT_ACTIVE",
}


async def _close_safely(
    websocket: WebSocket,
    code: int,
    reason: str,
) -> None:
    try:
        await websocket.close(code=code, reason=reason)
    except (OSError, RuntimeError, WebSocketDisconnect):
        return


async def _authenticated_error(
    websocket: WebSocket,
    room_id: UUID,
    code: str,
    message: str,
) -> None:
    try:
        await room_connection_hub.send_error(
            room_id,
            websocket,
            code,
            message,
        )
    except (SQLAlchemyError, RoomServiceError) as exc:
        logger.warning(
            "Could not send room WebSocket error (%s)",
            type(exc).__name__,
        )
    await _close_safely(websocket, 1008, "invalid_message")


@router.websocket("/ws/rooms/{room_code}")
async def room_websocket(websocket: WebSocket, room_code: str) -> None:
    await websocket.accept()
    room_id: UUID | None = None
    player_id: UUID | None = None
    connection_session_id: UUID | None = None
    registered = False

    try:
        raw_authentication = await asyncio.wait_for(
            websocket.receive_text(),
            timeout=settings.room_ws_authentication_timeout_seconds,
        )
        authentication_data = json.loads(raw_authentication)
        if (
            not isinstance(authentication_data, dict)
            or set(authentication_data)
            != {"type", "ticket", "connection_session_id"}
        ):
            raise ValueError("invalid authentication envelope")
        authentication = WebSocketAuthenticateMessage.model_validate(
            authentication_data
        )
        code = normalize_room_code(room_code)

        async with AsyncSessionLocal() as db:
            service = RoomService(db)
            room_id = await service.get_room_id_by_code(code)
            consumed = await service.consume_websocket_ticket(
                room_id,
                authentication.ticket,
                authentication.connection_session_id,
            )
        player_id = consumed.player_id
        connection_session_id = consumed.connection_session_id

        await room_connection_hub.register(
            room_id,
            websocket,
            player_id=player_id,
            connection_session_id=connection_session_id,
        )
        registered = True
        if not await room_connection_hub.send_snapshot(room_id, websocket):
            await _close_safely(websocket, 1008, "room_unavailable")
            return

        while True:
            raw_message = await websocket.receive_text()
            try:
                message = json.loads(raw_message)
            except json.JSONDecodeError:
                await _authenticated_error(
                    websocket,
                    room_id,
                    "INVALID_MESSAGE",
                    "The room message is invalid.",
                )
                return

            if not isinstance(message, dict) or not isinstance(message.get("type"), str):
                await _authenticated_error(
                    websocket,
                    room_id,
                    "INVALID_MESSAGE",
                    "The room message is invalid.",
                )
                return

            if message == {"type": "room.request_snapshot"}:
                if not await room_connection_hub.send_snapshot(room_id, websocket):
                    await _close_safely(websocket, 1008, "room_unavailable")
                    return
                continue

            if message == {"type": "room.heartbeat"}:
                async with AsyncSessionLocal() as db:
                    refreshed = await RoomService(db).refresh_presence_lease(
                        room_id,
                        player_id,
                        connection_session_id,
                    )
                if not refreshed:
                    await _authenticated_error(
                        websocket,
                        room_id,
                        "PRESENCE_EXPIRED",
                        "The room connection expired. Reconnect to continue.",
                    )
                    return
                continue

            await _authenticated_error(
                websocket,
                room_id,
                "INVALID_MESSAGE",
                "The room message is not supported.",
            )
            return

    except TimeoutError:
        logger.info("Room WebSocket authentication timed out")
        await _close_safely(websocket, 1008, "authentication_timeout")
    except WebSocketDisconnect:
        pass
    except (json.JSONDecodeError, RoomDomainError, ValidationError, ValueError):
        logger.info("Room WebSocket authentication rejected")
        await _close_safely(websocket, 1008, "authentication_failed")
    except RoomServiceError as exc:
        if exc.code in _AUTHENTICATION_ERROR_CODES:
            logger.info("Room WebSocket authentication rejected (%s)", exc.code)
            await _close_safely(websocket, 1008, "authentication_failed")
        else:
            logger.error("Room WebSocket room service failed (%s)", exc.code)
            await _close_safely(websocket, 1011, "server_error")
    except SQLAlchemyError as exc:
        logger.error(
            "Room WebSocket database operation failed (%s)",
            type(exc).__name__,
        )
        await _close_safely(websocket, 1011, "server_error")
    except Exception as exc:
        logger.error(
            "Unexpected room WebSocket failure (%s)",
            type(exc).__name__,
        )
        await _close_safely(websocket, 1011, "server_error")
    finally:
        if registered and room_id is not None:
            await room_connection_hub.unregister(room_id, websocket)
        if (
            room_id is not None
            and player_id is not None
            and connection_session_id is not None
        ):
            try:
                async with AsyncSessionLocal() as db:
                    await RoomService(db).close_presence_session(
                        room_id,
                        player_id,
                        connection_session_id,
                    )
            except (SQLAlchemyError, RoomServiceError) as exc:
                logger.error(
                    "Room WebSocket presence cleanup failed (%s)",
                    type(exc).__name__,
                )
