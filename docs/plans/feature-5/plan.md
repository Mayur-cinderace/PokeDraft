# Feature 5 — Auction Core Implementation Plan

**Status:** Phase 1 decision and contract freeze complete  
**Specification:** [spec.md](../../specs/feature-5/spec.md)  
**Migration base:** `0004_feature_4_room_management`  
**Feature 6 boundary:** AI bidding strategies are explicitly excluded.

## 1. Existing architecture and compatibility

- FastAPI routers are mounted under `/api`; room REST routes use `/api/rooms/{room_code}/...`.
- Room authentication uses `Authorization: Bearer <reconnect credential>`. `RoomService` hashes the credential and resolves the original human room player. An auction operation that requires connectivity must also verify a valid `RoomPresenceSession` lease; bearer identity alone is insufficient.
- Authenticated room WebSockets use `/api/ws/rooms/{room_code}` and the ticket/session handshake defined in the Feature 4 spec and `room_ws.py`. Ticket consumption activates the presence lease. Room sockets already support multiple sessions and local per-instance socket registries.
- Feature 4 serializes room mutations with a PostgreSQL room-row lock, emits `pg_notify('pokedraft_room_events', ...)` inside the mutation transaction, and recovers with a DB snapshot. Feature 5 must add an auction namespace and independent revision/action IDs without changing the existing `room.*` contract.
- Feature 3’s active version is selected by active `DatasetVersion` plus active `ValuationVersion` for the ruleset. The valuation service creates rows from `PokemonEligibility` IDs matching dataset and ruleset, without a status predicate. Feature 5 consumes the pinned `PokemonValuation` rows, not the later active endpoint.

## 2. Phase boundaries

### Phase 1 — Decision and contract freeze — complete

- Confirmed form-level uniqueness, 10-credit insufficient-data opening bid, five-credit custom-bid granularity, PASS/re-entry behavior, AI and presence handoffs, permanent-leader voiding, retry count/rounding, and connected-host authority.
- Finalized state machines, relational constraints, REST and WebSocket shapes, stable errors, revision semantics, idempotency, PostgreSQL clock rules, action-history recovery, and crash recovery.
- Deliverables are this plan and `docs/specs/feature-5/spec.md`. No implementation is part of this phase.

### Phase 2 — Domain models and migration

- Add auction SQLAlchemy models and Alembic `0005_feature_5_auction_core`.
- Add tables: `auction_sessions`, `auction_participants`, `auction_pool_items`, `auction_lots`, `auction_bids`, `auction_actions`, `auction_roster`, `auction_credit_ledger`, and `auction_requests`.
- Add exact FKs to `rooms`, `(room_id, player_id)` room players, the existing composite valuation-version/dataset key, and `(valuation_version_id, pokemon_id)` valuation rows.
- Add state/amount/count checks, unique pool/roster/ledger/action/idempotency keys, a partial unique open-lot index, and narrowly scoped triggers for state transitions, roster limits, and spending-cache consistency.
- Verify migration upgrade/downgrade against PostgreSQL without altering Feature 1–4 behavior.

### Phase 3 — Pure rules and valuation adapter

- Implement/test auction state transition, bid minimum, custom increment, PASS, reservation, roster capacity, opening bid, and attempt-round rules as domain logic.
- Pin the active dataset/valuation version once per auction. Load pool entries from its valuation rows and copy opening bid/status; map `insufficient_data` to 10.
- Generate and persist initial and retry orders server-side. Do not expose future order or accept client-selected valuation/pool inputs.
- No AI bidder, auction UI, or valuation recalculation.

### Phase 4 — Transactional service and REST API

- Add a dedicated `AuctionService` and `/api/rooms/{room_code}/auction` router.
- Implement create, start, snapshot, bid, PASS, and paged history routes with the Phase 1 schemas and stable errors.
- Reuse room credential resolution and presence-session checks. Any small shared helper extraction must preserve Feature 4 identity and presence behavior.
- Enforce room → auction → lot → participant lock order; use database `clock_timestamp()` only after locks.
- Persist action history, idempotency result, revisions, reservations, settlement, ledger, roster, and notifications atomically.
- Add PostgreSQL integration and independent-session concurrency tests before progressing.

### Phase 5 — Deadline, presence, and recovery worker

- Add a leaderless PostgreSQL-backed auction reconciler started/stopped through FastAPI lifespan.
- Reconcile expired lots, retry-round scheduling, all-human-disconnected suspension, reconnect resume, permanently departed leaders, room closure, and terminal state.
- Use row locks and state rechecks so multiple instances are safe. The REST bid path also settles expired lots and never accepts a late bid, independent of poll delay.
- On startup, scan durable auction state and repair overdue transitions; do not store timer state in process memory.

### Phase 6 — Additive WebSocket event forwarding

- Extend the existing shared room notification/hub path additively to route auction notifications and send `auction.snapshot`/`auction.update` to local sockets. Preserve room snapshot contents, `room_revision`, and all `room.*` event behavior.
- On authenticated connection and `room.request_snapshot`, send the authoritative auction snapshot when an auction exists.
- Insert one compact `pg_notify()` per auction mutation transaction. Build outbound `changes[]` from persisted action rows; one auction revision per transaction and distinct action UUIDs per change.
- Test post-commit delivery, rollback suppression, multi-instance forwarding, listener restart, duplicate/out-of-order signals, and snapshot/history repair.

### Phase 7 — Minimal frontend contract integration

- Add strict auction snapshot/action/error types and REST client functions.
- Extend the room socket consumer to track `room_revision` and `auction_revision` independently, deduplicate action IDs, and trigger snapshot/history recovery on gaps.
- Keep credentials and tickets in memory only. Do not build complete auction screens, bid UI, timers as authority, or AI behavior in this feature.

### Phase 8 — Verification and release gate

- Run backend unit and PostgreSQL integration suites, cross-instance and recovery tests, frontend Vitest tests, migration verification, Ruff, TypeScript checks, and production build.
- Verify the Feature 4 room contracts and Features 1–3 valuation behavior remain unchanged.
- Review redaction, single-writer invariants, idempotency replay, exactly-once settlement, stable errors, and complete action-history recovery.
- Stop after Feature 5. Do not start Feature 6.

## 3. Expected implementation areas

New backend files are expected for auction models, schemas, service, API, reconciliation, migration, and focused unit/integration tests. Register the router and reconciler in `backend/app/main.py`.

The only planned Feature 4 shared-code touchpoints are additive integration in `backend/app/services/room_notifications.py` and `backend/app/api/room_ws.py` (and lifecycle wiring in `main.py`) to multiplex auction snapshots/events over the existing authenticated room socket. These changes must not alter room authorization, presence, ticket, room revision, room event, or membership contracts. No Feature 4 files are to be changed as part of this Phase 1 documentation task.

## 4. Phase 1 exit criteria

- The spec and plan agree on all frozen gameplay and technical decisions.
- Pool selection matches the actual Feature 3 snapshot query and version relationships.
- Human/AI identity, credential resolution, active-session checks, room lock order, and notification behavior match actual Feature 4 implementation.
- Event IDs remain unique within compound transactions; reconnect recovers from snapshots and paginated durable history rather than relying on NOTIFY replay.
- No application code, schema migration, or Feature 1–4 file is changed during Phase 1.
