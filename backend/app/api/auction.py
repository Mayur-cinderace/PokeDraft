import logging
from collections.abc import Awaitable, Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.routing import APIRoute
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.schemas.auction import (
    AuctionErrorOut,
    AuctionHistoryOut,
    AuctionSnapshotOut,
    BidRequest,
    BidResponseOut,
    CreateAuctionRequest,
    PassRequest,
    PassResponseOut,
    StartAuctionRequest,
)
from app.services.auction import (
    AuctionService,
    AuctionServiceError,
    AuctionServiceResult,
)
from app.services.rate_limit import enforce_rate_limit

logger = logging.getLogger(__name__)


class AuctionRoute(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Awaitable[Response]]:
        original_handler = super().get_route_handler()

        async def handler(request: Request) -> Response:
            try:
                return await original_handler(request)
            except RequestValidationError:
                error = AuctionErrorOut(
                    code="INVALID_REQUEST",
                    message="The auction request is invalid.",
                )
                return JSONResponse(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    content=error.model_dump(mode="json", exclude_none=True),
                )

        return handler


router = APIRouter(
    prefix="/rooms/{room_code}/auction",
    tags=["auction"],
    route_class=AuctionRoute,
)
bearer_scheme = HTTPBearer(auto_error=False)


async def auction_service_error_handler(
    _request: Request,
    exc: AuctionServiceError,
) -> JSONResponse:
    del _request
    error = AuctionErrorOut(
        code=exc.code,
        message=exc.message,
        current_auction_revision=exc.current_auction_revision,
        minimum_next_bid=exc.minimum_next_bid,
        snapshot=exc.snapshot,
    )
    return JSONResponse(
        status_code=exc.status_code,
        content=error.model_dump(mode="json", exclude_none=True),
    )


async def _credential(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer_scheme),
    ],
) -> str:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AuctionServiceError(
            "UNAUTHORIZED_PLAYER",
            "A bearer reconnect credential is required.",
        )
    return credentials.credentials


def _idempotency_key(value: str | None) -> UUID:
    if value is None:
        raise AuctionServiceError(
            "INVALID_IDEMPOTENCY_KEY",
            "A valid Idempotency-Key UUID is required.",
        )
    try:
        return UUID(value)
    except ValueError as exc:
        raise AuctionServiceError(
            "INVALID_IDEMPOTENCY_KEY",
            "A valid Idempotency-Key UUID is required.",
        ) from exc


async def _mutation(
    operation: Awaitable[AuctionServiceResult],
) -> JSONResponse:
    try:
        result = await operation
    except IntegrityError:
        error = AuctionErrorOut(
            code="CONCURRENCY_CONFLICT",
            message="The auction changed concurrently. Retry the request.",
        )
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content=error.model_dump(mode="json", exclude_none=True),
        )
    except SQLAlchemyError as exc:
        logger.warning("Auction database operation failed (%s)", type(exc).__name__)
        error = AuctionErrorOut(
            code="DATABASE_ERROR",
            message="The auction database operation could not be completed.",
        )
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=error.model_dump(mode="json", exclude_none=True),
        )
    return JSONResponse(status_code=result.status_code, content=result.body)


async def _read[T](operation: Awaitable[T]) -> T:
    try:
        return await operation
    except SQLAlchemyError as exc:
        logger.warning("Auction database read failed (%s)", type(exc).__name__)
        raise AuctionServiceError(
            "DATABASE_ERROR",
            "The auction database operation could not be completed.",
        ) from exc


@router.post(
    "",
    response_model=AuctionSnapshotOut,
    status_code=status.HTTP_201_CREATED,
    responses={400: {"model": AuctionErrorOut}, 409: {"model": AuctionErrorOut}},
)
async def create_auction(
    room_code: str,
    _payload: CreateAuctionRequest,
    credential: Annotated[str, Depends(_credential)],
    db: Annotated[AsyncSession, Depends(get_db)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> Response:
    del _payload
    return await _mutation(
        AuctionService(db).create_auction(
            room_code,
            credential,
            _idempotency_key(idempotency_key),
        )
    )


@router.post(
    "/start",
    response_model=AuctionSnapshotOut,
    responses={400: {"model": AuctionErrorOut}, 409: {"model": AuctionErrorOut}},
)
async def start_auction(
    room_code: str,
    payload: StartAuctionRequest,
    credential: Annotated[str, Depends(_credential)],
    db: Annotated[AsyncSession, Depends(get_db)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> Response:
    return await _mutation(
        AuctionService(db).start_auction(
            room_code,
            credential,
            _idempotency_key(idempotency_key),
            payload.expected_auction_revision,
        )
    )


@router.get("", response_model=AuctionSnapshotOut)
async def get_auction(
    room_code: str,
    credential: Annotated[str, Depends(_credential)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AuctionSnapshotOut:
    return await _read(AuctionService(db).get_snapshot(room_code, credential))


@router.post(
    "/bids",
    response_model=BidResponseOut,
    status_code=status.HTTP_201_CREATED,
    responses={400: {"model": AuctionErrorOut}, 409: {"model": AuctionErrorOut}},
)
async def submit_bid(
    room_code: str,
    payload: BidRequest,
    request: Request,
    credential: Annotated[str, Depends(_credential)],
    db: Annotated[AsyncSession, Depends(get_db)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> Response:
    await enforce_rate_limit(
        db,
        request,
        scope="auction_bid",
        limit=settings.auction_bid_rate_limit_per_minute,
    )
    return await _mutation(
        AuctionService(db).submit_bid(
            room_code,
            credential,
            _idempotency_key(idempotency_key),
            lot_id=payload.lot_id,
            amount=payload.amount,
            expected_auction_revision=payload.expected_auction_revision,
        )
    )


@router.post(
    "/pass",
    response_model=PassResponseOut,
    responses={400: {"model": AuctionErrorOut}, 409: {"model": AuctionErrorOut}},
)
async def pass_lot(
    room_code: str,
    payload: PassRequest,
    credential: Annotated[str, Depends(_credential)],
    db: Annotated[AsyncSession, Depends(get_db)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> Response:
    return await _mutation(
        AuctionService(db).pass_lot(
            room_code,
            credential,
            _idempotency_key(idempotency_key),
            lot_id=payload.lot_id,
            expected_auction_revision=payload.expected_auction_revision,
            full=payload.full,
        )
    )


@router.get("/history", response_model=AuctionHistoryOut)
async def get_auction_history(
    room_code: str,
    credential: Annotated[str, Depends(_credential)],
    db: Annotated[AsyncSession, Depends(get_db)],
    after_sequence: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> AuctionHistoryOut:
    return await _read(
        AuctionService(db).get_history(
            room_code,
            credential,
            after_sequence=after_sequence,
            limit=limit,
        )
    )
