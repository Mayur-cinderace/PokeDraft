from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    """Application settings with working-directory-independent .env resolution."""

    app_env: str = "development"
    database_url: str = "postgresql+asyncpg://pokedraft:pokedraft@localhost:5432/pokedraft"
    test_database_url: str = (
        "postgresql+asyncpg://pokedraft:pokedraft@localhost:5432/pokedraft_test"
    )
    cors_origins: list[str] = ["http://localhost:5173"]

    model_config = SettingsConfigDict(
        env_file=(ROOT_DIR / ".env", BACKEND_DIR / ".env"),
        extra="ignore",
    )


settings = Settings()
