from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import Request

from app.services.rate_limit import enforce_rate_limit


class RateLimitResult:
    def __init__(self, request_count: int, retry_after: int = 1) -> None:
        self.request_count = request_count
        self.retry_after = retry_after

    def one(self) -> tuple[int, int]:
        return self.request_count, self.retry_after


def request_from_ip(address: str = "198.51.100.7") -> Request:
    return Request(
        {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/rooms",
            "raw_path": b"/api/rooms",
            "query_string": b"",
            "headers": [],
            "client": (address, 54321),
            "server": ("testserver", 80),
        }
    )


@pytest.mark.asyncio
async def test_rate_limiter_returns_retry_after_when_limit_is_exceeded() -> None:
    db = AsyncMock(spec=AsyncSession)
    db.execute.side_effect = [RateLimitResult(2, 23), None]

    with pytest.raises(HTTPException) as error:
        await enforce_rate_limit(
            db,
            request_from_ip(),
            scope="room_create",
            limit=1,
        )

    assert error.value.status_code == 429
    assert error.value.headers == {"Retry-After": "23"}
    assert db.execute.await_count == 2
    assert db.execute.await_args_list[0].args[1]["client_ip"] == "198.51.100.7"
    db.commit.assert_awaited_once()
    db.rollback.assert_not_awaited()


@pytest.mark.asyncio
async def test_rate_limiter_fails_closed_when_counter_storage_fails() -> None:
    db = AsyncMock(spec=AsyncSession)
    db.execute.side_effect = SQLAlchemyError("database unavailable")

    with pytest.raises(HTTPException) as error:
        await enforce_rate_limit(
            db,
            request_from_ip(),
            scope="auction_bid",
            limit=30,
        )

    assert error.value.status_code == 503
    assert error.value.detail["code"] == "RATE_LIMIT_UNAVAILABLE"
    db.commit.assert_not_awaited()
    db.rollback.assert_awaited_once()
