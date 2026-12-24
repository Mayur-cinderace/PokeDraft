from pathlib import Path

from fastapi.middleware.cors import CORSMiddleware

from app.core.config import BACKEND_DIR, ROOT_DIR, Settings
from app.main import app


def test_env_paths_are_working_directory_independent(tmp_path: Path, monkeypatch) -> None:
    """Settings resolves root/backend .env paths regardless of current working directory."""
    monkeypatch.chdir(tmp_path)
    s = Settings()
    assert BACKEND_DIR.name == "backend"
    assert ROOT_DIR == BACKEND_DIR.parent
    assert s.database_url.startswith("postgresql+asyncpg://")


def test_cors_origins_parses_json_list() -> None:
    """CORS_ORIGINS JSON list parses cleanly into a Python list."""
    s = Settings(cors_origins=["http://localhost:5173", "http://127.0.0.1:5173"])
    assert s.cors_origins == ["http://localhost:5173", "http://127.0.0.1:5173"]


def test_cors_credentials_disabled() -> None:
    """CORSMiddleware keeps allow_credentials disabled for Feature 1."""
    cors_middlewares = [m for m in app.user_middleware if m.cls is CORSMiddleware]
    assert len(cors_middlewares) == 1
    assert cors_middlewares[0].kwargs.get("allow_credentials") is False


def test_room_presence_timing_defaults() -> None:
    s = Settings(_env_file=None)
    assert s.room_reconnect_grace_seconds == 60
    assert s.room_ws_ticket_lifetime_seconds == 30
    assert s.room_ws_authentication_timeout_seconds == 12
    assert s.room_ws_heartbeat_interval_seconds == 10
    assert s.room_presence_lease_seconds == 30
    assert s.room_reconciliation_interval_seconds == 5
