import logging
from typing import Literal

from fastapi import HTTPException, Request, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

RateLimitScope = Literal[
    "room_create",
    "room_join",
    "room_reconnect",
    "auction_bid",
]

_RECORD_REQUEST = text(
    """
    WITH current_window AS (
        SELECT date_trunc('minute', clock_timestamp()) AS window_started_at
    ),
    updated AS (
        INSERT INTO api_rate_limits (
            scope, client_ip, window_started_at, request_count
        )
        SELECT :scope, :client_ip, window_started_at, 1
        FROM current_window
        ON CONFLICT (scope, client_ip) DO UPDATE
        SET request_count = CASE
                WHEN api_rate_limits.window_started_at < EXCLUDED.window_started_at
                    THEN 1
                ELSE api_rate_limits.request_count + 1
            END,
            window_started_at = GREATEST(
                api_rate_limits.window_started_at,
                EXCLUDED.window_started_at
            )
        RETURNING request_count, window_started_at
    )
    SELECT
        request_count,
        GREATEST(
            1,
            CEIL(EXTRACT(EPOCH FROM (
                window_started_at + interval '1 minute' - clock_timestamp()
            )))
        )::integer AS retry_after
    FROM updated
    """
)


async def enforce_rate_limit(
    db: AsyncSession,
    request: Request,
    *,
    scope: RateLimitScope,
    limit: int,
) -> None:
    if request.client is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "RATE_LIMIT_UNAVAILABLE", "message": "Request source unavailable."},
        )

    try:
        result = await db.execute(
            _RECORD_REQUEST,
            {"scope": scope, "client_ip": request.client.host},
        )
        request_count, retry_after = result.one()
        await db.execute(
            text(
                "DELETE FROM api_rate_limits "
                "WHERE window_started_at < clock_timestamp() - interval '24 hours'"
            )
        )
        await db.commit()
    except SQLAlchemyError as exc:
        await db.rollback()
        logger.warning(
            "API rate-limit persistence failed scope=%s (%s)",
            scope,
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "RATE_LIMIT_UNAVAILABLE",
                "message": "The request could not be rate-limited.",
            },
        ) from exc

    if request_count > limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={"code": "RATE_LIMITED", "message": "Too many requests."},
            headers={"Retry-After": str(retry_after)},
        )
