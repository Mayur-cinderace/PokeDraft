from collections.abc import AsyncGenerator

import pytest
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings


def get_verified_test_database_url() -> str:
    """Ensure integration tests only ever target the isolated pokedraft_test database."""
    url = settings.test_database_url
    parsed = make_url(url)
    if parsed.database != "pokedraft_test":
        pytest.fail(
            f"Refusing to run integration tests against non-isolated database '{parsed.database}'. "
            "Expected 'pokedraft_test'."
        )
    return url


@pytest.fixture
async def test_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Provide an isolated AsyncSession connected strictly to pokedraft_test."""
    url = get_verified_test_database_url()
    engine = create_async_engine(url, pool_pre_ping=True)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with session_factory() as session:
            yield session
    finally:
        await engine.dispose()
