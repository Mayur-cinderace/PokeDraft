from pathlib import Path

from pydantic import Field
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
    battle_engine_url: str = "http://127.0.0.1:8100"
    # How long a disconnected player keeps their seat and team. A separate setting, so an
    # older .env with the 60-second grace value cannot bring back the short expiry.
    room_seat_hold_seconds: int = Field(default=2_592_000, ge=1)  # 30 days
    room_reconnect_grace_seconds: int = Field(default=60, ge=1)
    room_ws_ticket_lifetime_seconds: int = Field(default=30, ge=1)
    room_ws_authentication_timeout_seconds: int = Field(default=12, ge=1)
    room_ws_heartbeat_interval_seconds: int = Field(default=10, ge=1)
    room_presence_lease_seconds: int = Field(default=30, ge=1)
    room_reconciliation_interval_seconds: int = Field(default=5, ge=1)
    room_create_rate_limit_per_minute: int = Field(default=5, ge=1, le=1000)
    room_join_rate_limit_per_minute: int = Field(default=10, ge=1, le=1000)
    room_reconnect_rate_limit_per_minute: int = Field(default=20, ge=1, le=1000)
    auction_bid_rate_limit_per_minute: int = Field(default=30, ge=1, le=1000)
    auction_worker_interval_seconds: float = Field(default=1.0, ge=1, le=60)
    auction_worker_batch_size: int = Field(default=50, ge=1, le=500)
    auction_worker_retry_attempts: int = Field(default=3, ge=1, le=10)
    auction_worker_retry_backoff_seconds: float = Field(default=0.25, ge=0, le=10)
    auction_audit_interval_seconds: int = Field(default=30, ge=1)
    ai_bidding_enabled: bool = True
    ai_worker_interval_seconds: float = Field(default=1.0, ge=0.1, le=30)
    ai_decision_timeout_seconds: float = Field(default=5.0, ge=0.1, le=30)

    model_config = SettingsConfigDict(
        env_file=(ROOT_DIR / ".env", BACKEND_DIR / ".env"),
        extra="ignore",
    )


settings = Settings()
