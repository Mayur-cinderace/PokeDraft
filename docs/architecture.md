# Architecture

PokéDraft uses a React/Vite frontend, a FastAPI backend, SQLAlchemy async sessions, and
PostgreSQL as the source of truth. Database migrations are managed by Alembic; Pokémon
data ingestion and valuation generation are explicit backend CLI operations.

## Runtime components

- Room and auction HTTP APIs authenticate players with server-issued reconnect credentials.
- Room WebSockets use short-lived, single-use tickets. Room snapshots and auction snapshots
  are authoritative; PostgreSQL notifications are delivery hints, not the durable event store.
- Room presence and reconnect grace are persisted in PostgreSQL. The room reconciliation
  worker expires stale leases and grace periods.
- Auction deadlines and invariant audits are handled by a polling reconciliation worker.
- AI decisions are made by a separate polling coordinator and persisted through the same
  auction service paths that validate human and AI actions.
- Rate-limit counters are stored in PostgreSQL so limits are shared by backend processes;
  stale counters are pruned after 24 hours.

PostgreSQL stores room, presence, auction, action, roster, ledger, valuation, and rate-limit
state. The frontend keeps reconnect credentials only in memory; refreshing the page cannot
restore the seat.

## Local services

`docker-compose.yml` runs PostgreSQL 16. Run the backend with `uvicorn` and the frontend
with Vite as described in the repository [README](../README.md).
