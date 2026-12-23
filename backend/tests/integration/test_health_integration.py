from collections.abc import AsyncGenerator

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.main import app


async def test_health_live_postgres(
    client: AsyncClient,
    test_db_session: AsyncSession,
) -> None:
    """Verify GET /api/health succeeds against the isolated pokedraft_test database."""

    async def _override_db() -> AsyncGenerator[AsyncSession, None]:
        yield test_db_session

    app.dependency_overrides[get_db] = _override_db
    try:
        resp = await client.get("/api/health")
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["database"] == "connected"
