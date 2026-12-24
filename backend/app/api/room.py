from collections.abc import Awaitable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.schemas.room import (
    AddAiPlayerRequest,
    CreateRoomRequest,
    CreateRoomResponse,
    DisplayNameUpdateRequest,
    InitializeRoomResponse,
    JoinRoomRequest,
    JoinRoomResponse,
    LeaveRoomResponse,
    ReconnectRoomResponse,
    RoomErrorOut,
    RoomPlayerOut,
    RoomSnapshotOut,
    WsTicketRequest,
    WsTicketResponse,
)
from app.services.rate_limit import enforce_rate_limit
from app.services.room import (
    RoomDomainError,
    RoomService,
    RoomServiceError,
    normalize_room_code,
)

router = APIRouter(prefix="/rooms", tags=["rooms"])
bearer_scheme = HTTPBearer(auto_error=False)

_ERROR_STATUS = {
    "INVALID_ROOM_CODE": status.HTTP_400_BAD_REQUEST,
    "INVALID_REQUEST": status.HTTP_400_BAD_REQUEST,
    "UNAUTHORIZED_PLAYER": status.HTTP_401_UNAUTHORIZED,
    "ROOM_NOT_FOUND": status.HTTP_404_NOT_FOUND,
    "ROOM_FULL": status.HTTP_409_CONFLICT,
    "ROOM_NOT_LOBBY": status.HTTP_409_CONFLICT,
    "PLAYER_NOT_ACTIVE": status.HTTP_409_CONFLICT,
    "RECONNECT_EXPIRED": status.HTTP_409_CONFLICT,
    "CONCURRENCY_CONFLICT": status.HTTP_409_CONFLICT,
    "INVALID_RECONNECT_CREDENTIAL": status.HTTP_403_FORBIDDEN,
    "HOST_REQUIRED": status.HTTP_403_FORBIDDEN,
    "ROOM_CLOSED": status.HTTP_410_GONE,
    "DATABASE_ERROR": status.HTTP_503_SERVICE_UNAVAILABLE,
    "ROOM_OPERATION_FAILED": status.HTTP_500_INTERNAL_SERVER_ERROR,
    "ROOM_CODE_GENERATION_FAILED": status.HTTP_500_INTERNAL_SERVER_ERROR,
}


async def room_service_error_handler(
    _request: Request,
    exc: RoomServiceError,
) -> JSONResponse:
    status_code = _ERROR_STATUS.get(exc.code)
    if status_code is None:
        error = RoomErrorOut(
            code="ROOM_OPERATION_FAILED",
            message="The room operation could not be completed.",
        )
        status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
    else:
        error = RoomErrorOut(code=exc.code, message=exc.message)
    return JSONResponse(
        status_code=status_code,
        content=error.model_dump(),
    )


async def _reconnect_credential(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer_scheme),
    ],
) -> str:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise RoomServiceError(
            "UNAUTHORIZED_PLAYER",
            "A bearer reconnect credential is required.",
        )
    return credentials.credentials


def _validated_room_code(room_code: str) -> str:
    try:
        return normalize_room_code(room_code)
    except RoomDomainError as exc:
        raise RoomServiceError("INVALID_ROOM_CODE", "Room code is invalid.") from exc


def _service(db: AsyncSession) -> RoomService:
    return RoomService(
        db,
        ws_ticket_lifetime_seconds=settings.room_ws_ticket_lifetime_seconds,
    )


async def _run_service_operation[T](operation: Awaitable[T]) -> T:
    try:
        return await operation
    except IntegrityError as exc:
        raise RoomServiceError(
            "CONCURRENCY_CONFLICT",
            "The room changed concurrently. Retry the request.",
        ) from exc


def _require_issued_credential(
    player: RoomPlayerOut | None,
    credential: str | None,
) -> tuple[RoomPlayerOut, str]:
    if player is None or credential is None:
        raise RoomServiceError(
            "ROOM_OPERATION_FAILED",
            "The room operation did not issue the required credentials.",
        )
    return player, credential


@router.post(
    "",
    response_model=CreateRoomResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_room(
    payload: CreateRoomRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CreateRoomResponse:
    await enforce_rate_limit(
        db,
        request,
        scope="room_create",
        limit=settings.room_create_rate_limit_per_minute,
    )
    result = await _run_service_operation(_service(db).create_room(payload.display_name))
    player, reconnect_token = _require_issued_credential(
        result.player,
        result.reconnect_token,
    )
    return CreateRoomResponse(
        room=result.room,
        player=player,
        reconnect_token=reconnect_token,
    )


@router.post(
    "/{room_code}/join",
    response_model=JoinRoomResponse,
    status_code=status.HTTP_201_CREATED,
)
async def join_room(
    room_code: str,
    payload: JoinRoomRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> JoinRoomResponse:
    await enforce_rate_limit(
        db,
        request,
        scope="room_join",
        limit=settings.room_join_rate_limit_per_minute,
    )
    code = _validated_room_code(room_code)
    result = await _run_service_operation(_service(db).join_room(code, payload.display_name))
    player, reconnect_token = _require_issued_credential(
        result.player,
        result.reconnect_token,
    )
    return JoinRoomResponse(
        room=result.room,
        player=player,
        reconnect_token=reconnect_token,
    )


@router.get("/{room_code}", response_model=RoomSnapshotOut)
async def get_room_snapshot(
    room_code: str,
    credential: Annotated[str, Depends(_reconnect_credential)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> RoomSnapshotOut:
    code = _validated_room_code(room_code)
    return await _run_service_operation(
        _service(db).get_authorized_snapshot(code, credential)
    )


@router.post("/{room_code}/leave", response_model=LeaveRoomResponse)
async def leave_room(
    room_code: str,
    credential: Annotated[str, Depends(_reconnect_credential)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> LeaveRoomResponse:
    code = _validated_room_code(room_code)
    return await _run_service_operation(_service(db).leave_room(code, credential))


@router.patch("/{room_code}/display-name", response_model=RoomSnapshotOut)
async def update_display_name(
    room_code: str,
    payload: DisplayNameUpdateRequest,
    credential: Annotated[str, Depends(_reconnect_credential)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> RoomSnapshotOut:
    code = _validated_room_code(room_code)
    return await _run_service_operation(
        _service(db).update_display_name(code, credential, payload.display_name)
    )


@router.post("/{room_code}/players/ai", response_model=RoomSnapshotOut)
async def add_ai_player(
    room_code: str,
    payload: AddAiPlayerRequest,
    credential: Annotated[str, Depends(_reconnect_credential)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> RoomSnapshotOut:
    code = _validated_room_code(room_code)
    return await _run_service_operation(
        _service(db).add_ai_player(
            code, credential, payload.display_name, payload.strategy_id
        )
    )


@router.delete(
    "/{room_code}/players/{player_id}/ai",
    response_model=RoomSnapshotOut,
)
async def remove_ai_player(
    room_code: str,
    player_id: UUID,
    credential: Annotated[str, Depends(_reconnect_credential)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> RoomSnapshotOut:
    code = _validated_room_code(room_code)
    return await _run_service_operation(
        _service(db).remove_ai_player(code, credential, player_id)
    )


@router.post(
    "/{room_code}/initialize",
    response_model=InitializeRoomResponse,
)
async def initialize_room(
    room_code: str,
    credential: Annotated[str, Depends(_reconnect_credential)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> InitializeRoomResponse:
    code = _validated_room_code(room_code)
    return await _run_service_operation(
        _service(db).initialize_room(code, credential)
    )


@router.post(
    "/{room_code}/reconnect",
    response_model=ReconnectRoomResponse,
)
async def reconnect_room(
    room_code: str,
    credential: Annotated[str, Depends(_reconnect_credential)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ReconnectRoomResponse:
    await enforce_rate_limit(
        db,
        request,
        scope="room_reconnect",
        limit=settings.room_reconnect_rate_limit_per_minute,
    )
    code = _validated_room_code(room_code)
    result = await _run_service_operation(
        _service(db).reconnect_room(code, credential)
    )
    if result.player is None:
        raise RoomServiceError(
            "ROOM_OPERATION_FAILED",
            "The reconnect operation did not return the player identity.",
        )
    return ReconnectRoomResponse(room=result.room, player=result.player)


@router.post(
    "/{room_code}/ws-ticket",
    response_model=WsTicketResponse,
)
async def issue_websocket_ticket(
    room_code: str,
    payload: WsTicketRequest,
    credential: Annotated[str, Depends(_reconnect_credential)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> WsTicketResponse:
    code = _validated_room_code(room_code)
    return await _run_service_operation(
        _service(db).issue_websocket_ticket(
            code,
            credential,
            payload.connection_session_id,
        )
    )



