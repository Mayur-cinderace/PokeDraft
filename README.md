# PokéDraft

Real-time multiplayer Pokémon auction drafting platform.

## Supported Runtime Versions

- **Python**: `>= 3.12` (managed with [`uv`](https://docs.astral.sh/uv/) and `backend/uv.lock`)
- **Node.js**: `>= 22.12` (verified on `v26.13.0`, managed with `npm` and `frontend/package-lock.json`)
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
uv run python -m app.cli.ingest_pokemon_data
uv run python -m app.cli.compute_valuations
uv run uvicorn app.main:app --reload
```

Load the Pokémon dataset and compute its valuation snapshot after migrations and before
starting a draft. Without these commands, no Pokémon pool is available to an auction.

### Battle Engine (doubles, Reg M-D)

Run this in its own terminal. The first install needs internet access and compiles Pokémon Showdown
(pinned to one commit, MIT licence).

```powershell
cd battle-engine
npm install
npm start
```

It listens on `127.0.0.1:8100` (`BATTLE_ENGINE_PORT` to change it, with `BATTLE_ENGINE_URL` set to
match for the backend). The auction works without it. Run `uv run alembic upgrade head` once to add
the battle tables and saved team sets. Tests: `npm test` and `npm run check-roster`.
To play an AI drafter, save your team, then press **Play** next to them. Battles are saved after every
turn: after a refresh or restart, rejoin the room and the battle reopens. Run
`uv run alembic upgrade head` after updating (migration `0011_live_battles`), and restart the engine.
When the auction ends, leave full screen to set up your team in the Doubles battles panel.

### Random Battle

Open **Random Battle** in the navigation; no room or auction is needed. After updating, run
`uv run alembic upgrade head` (migration `0012_random_battles`) and restart the battle engine.
Team art needs the ingested Pokémon data. Saved battles belong to the browser that started them.

### 4. Frontend Setup

```powershell
cd frontend
npm ci
npm run dev
```

Open `http://localhost:5173`.

The room API limits room creation to 5 requests/minute per client IP, joining to 10,
reconnecting to 20, and bidding to 30. Configure these values with the
`ROOM_*_RATE_LIMIT_PER_MINUTE` and `AUCTION_BID_RATE_LIMIT_PER_MINUTE` environment
variables. Counters are kept in PostgreSQL and expire after 24 hours. When deployed behind
a proxy, configure Uvicorn's trusted proxy handling so `request.client.host` reflects a
validated client address.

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
