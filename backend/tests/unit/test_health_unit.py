from collections.abc import AsyncGenerator

from httpx import AsyncClient

from app.core.database import get_db
from app.main import app


class _HealthySession:
    async def execute(self, _stmt) -> int:
        return 1


class _FailingSession:
    async def execute(self, _stmt) -> None:
        raise RuntimeError(
            "FATAL: password authentication failed for "
            "postgresql+asyncpg://secret_user:super_secret_pw@db.internal:5432/pokedraft"
        )


async def test_health_returns_200_when_db_succeeds(client: AsyncClient) -> None:
    async def _override_db() -> AsyncGenerator[_HealthySession, None]:
        yield _HealthySession()

    app.dependency_overrides[get_db] = _override_db
    try:
        resp = await client.get("/api/health")
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["database"] == "connected"
    assert "environment" in body


async def test_health_returns_503_and_redacts_errors_when_db_fails(
    client: AsyncClient,
) -> None:
    async def _override_db() -> AsyncGenerator[_FailingSession, None]:
        yield _FailingSession()

    app.dependency_overrides[get_db] = _override_db
    try:
        resp = await client.get("/api/health")
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 503
    assert resp.json() == {"status": "error", "database": "unavailable"}
    raw_text = resp.text
    assert "super_secret_pw" not in raw_text
    assert "secret_user" not in raw_text
    assert "asyncpg" not in raw_text
    assert "RuntimeError" not in raw_text
