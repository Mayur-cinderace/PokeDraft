# PokéDraft

Real-time multiplayer Pokémon auction drafting platform.

## Supported Runtime Versions

- **Python**: `>= 3.12` (managed with [`uv`](https://docs.astral.sh/uv/) and `backend/uv.lock`)
- **Node.js**: `>= 22` (verified on `v26.13.0`, managed with `npm` and `frontend/package-lock.json`)
- **PostgreSQL**: `16` (pinned in `docker-compose.yml`) or compatible local PostgreSQL installation

## Setup & Local Development

### 1. Environment Configuration

Copy `.env.example` to `.env` in the repository root and adjust values if needed:

```powershell
Copy-Item .env.example .env
```

### 2. PostgreSQL Setup (Choose One)

#### Option A: Docker Compose (PostgreSQL 16)

```powershell
docker compose up -d
```

Create the isolated test database `pokedraft_test` (used exclusively by integration tests):

```powershell
docker compose exec postgres psql -U pokedraft -d pokedraft -c "CREATE DATABASE pokedraft_test;"
```

#### Option B: Existing Local PostgreSQL Installation

Ensure your local PostgreSQL server is running, create databases `pokedraft` and `pokedraft_test` (plus matching role/credentials), and set `DATABASE_URL` and `TEST_DATABASE_URL` in `.env`.

### 3. Backend Setup & Migrations

```powershell
cd backend
uv sync --locked
uv run alembic upgrade head
uv run uvicorn app.main:app --reload
```

### 4. Frontend Setup

```powershell
cd frontend
npm ci
npm run dev
```

Open `http://localhost:5173`.

## Verification Commands

### Backend

```powershell
cd backend
uv run pytest tests/unit -v
uv run pytest tests/integration -v
uv run ruff check .
```

### Frontend

```powershell
cd frontend
npm test -- --run
npm run build
```
