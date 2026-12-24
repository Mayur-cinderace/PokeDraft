# Feature 4 - Room and Player Management: Implementation Plan

**Status:** Draft Implementation Plan
**Approved Requirements:** `docs/specs/feature-4/spec.md`
**Scope:** Multiplayer room/lobby foundation only; no auction execution

---

## 1. Repository and Architecture Assessment

### 1.1 Existing Architecture

#### Backend

- FastAPI application in `backend/app/main.py`
- Async SQLAlchemy 2.0 in `backend/app/core/database.py`
- PostgreSQL via asyncpg and `docker-compose.yml`
- Pydantic request/response models in feature schema modules
- Alembic migrations under `backend/alembic/versions`
- Feature logic in `backend/app/services`
- SQLAlchemy models in `backend/app/models`
- REST routers in `backend/app/api`
- Integration tests isolated to `pokedraft_test`
- Existing unit-test style uses pytest with async fixtures and mocked/isolated sessions
- Existing API convention is `/api/...`
- Existing error convention is FastAPI `HTTPException` and Pydantic response models

`backend/app/core/config.py` uses `pydantic-settings` and environment-backed settings. It is the appropriate location for:

- reconnect grace seconds, default `60`;
- WebSocket ticket TTL seconds, default `30`;
- future configuration such as reconciliation interval.

No Redis or external message broker is present or required.

#### Frontend

- React 19, TypeScript, Vite, and Vitest
- Existing app shell in `frontend/src/App.tsx`
- Existing design-system primitives:
  - `frontend/src/design-system/components/Button.tsx`
  - `frontend/src/design-system/components/Card.tsx`
  - `frontend/src/design-system/components/StateBanner.tsx`
  - `frontend/src/design-system/components/StatusPill.tsx`
- Existing fetch hooks and API clients use browser `fetch`
- Existing frontend tests use Testing Library and Vitest

### 1.2 Relevant Existing Files

#### Reuse directly

- `backend/app/core/database.py`
  - Reuse `Base`, `engine`, `AsyncSessionLocal`, and `get_db`.
- `backend/app/core/config.py`
  - Extend settings for grace and ticket lifetimes and reconciliation interval.
- `backend/app/main.py`
  - Register room REST and WebSocket routers.
  - Attach lifespan tasks for PostgreSQL NOTIFY subscription and lightweight grace reconciliation.
- `backend/app/models/valuation.py`
  - Follow SQLAlchemy model conventions and constraint declarations.
- `backend/app/schemas/valuation.py`
  - Follow Pydantic schema and validation conventions.
- `backend/app/api/valuation.py`
  - Follow async router/session dependency patterns.
- `backend/tests/conftest.py`
  - Reuse the ASGI test client fixture.
- `backend/tests/integration/conftest.py`
  - Reuse the isolated `pokedraft_test` database enforcement.
- `backend/tests/integration/test_migrations_integration.py`
  - Extend migration verification patterns.
- `frontend/src/App.tsx`
  - Integrate the room/lobby view as a top-level application mode/tab.
- `frontend/src/design-system/components/*`
  - Reuse buttons, cards, status pills, and state banners.
- `frontend/src/hooks/useBackendHealth.ts`
  - Reuse polling/controller patterns where useful for a room snapshot hook.
- `frontend/src/__tests__/setup.ts`
- `frontend/src/__tests__/App.test.tsx`

#### New Feature 4 modules

Planned backend additions:

- `backend/app/models/room.py`
- `backend/app/schemas/room.py`
- `backend/app/services/room.py`
- `backend/app/services/room_reconciliation.py`
- `backend/app/services/room_notifications.py`
- `backend/app/api/room.py`
- `backend/alembic/versions/0004_feature_4_room_management.py`
- `backend/tests/unit/test_room_unit.py`
- `backend/tests/unit/test_room_concurrency_unit.py`
- `backend/tests/unit/test_room_ticket_unit.py`
- `backend/tests/integration/test_room_integration.py`
- `backend/tests/integration/test_room_concurrency_integration.py`
- `backend/tests/integration/test_room_websocket_integration.py`
- `backend/tests/integration/test_room_migrations_integration.py`

Planned frontend additions:

- `frontend/src/types/room.ts`
- `frontend/src/api/roomClient.ts`
- `frontend/src/hooks/useRoom.ts`
- `frontend/src/hooks/useRoomSocket.ts`
- `frontend/src/components/room/CreateRoom.tsx`
- `frontend/src/components/room/JoinRoom.tsx`
- `frontend/src/components/room/Lobby.tsx`
- `frontend/src/components/room/PlayerRoster.tsx`
- `frontend/src/components/room/PresencePill.tsx`
- `frontend/src/__tests__/room/RoomClient.test.ts`
- `frontend/src/__tests__/room/Lobby.test.tsx`
- `frontend/src/__tests__/room/useRoomSocket.test.tsx`

Exact names can vary if implementation conventions suggest a simpler split, but the responsibilities must remain separated.

### 1.3 Existing Infrastructure Reuse

Reuse:

- FastAPI lifespan for cleanup and background reconciliation/listener startup;
- async SQLAlchemy sessions and PostgreSQL row locking;
- Alembic/`pokedraft_test`;
- Pydantic validation;
- existing React design-system components;
- PostgreSQL NOTIFY instead of Redis or an external broker;
- existing Vitest, Testing Library, pytest, and pytest-asyncio infrastructure.

No new dependency is required for room REST/WebSocket support. WebSocket support is already available through the FastAPI/Uvicorn standard stack.

---

## 2. Database Design and Migration

### 2.1 Migration

Create Alembic revision:

- `backend/alembic/versions/0004_feature_4_room_management.py`
- `revision = "0004_feature_4_room_management"`
- `down_revision = "0003_feature_3_valuation"`

Upgrade order:

1. Create `rooms`.
2. Create `room_players`.
3. Add or attach the deferrable room host foreign key.
4. Create `room_ws_tickets`.
5. Create `room_presence_sessions` for server-managed leased presence sessions.
6. Add constraints, indexes, partial indexes, and triggers.
7. Verify the migration against `pokedraft_test`.

Downgrade order must reverse all trigger/function, table, index, and constraint additions.

The migration must be forward-tested from the current `0003` head and downgrade-tested cleanly to `0003`.

### 2.2 `rooms`

Recommended PostgreSQL/SQLAlchemy shape:

| Column | Type | Requirement |
|---|---|---|
| `id` | UUID | Primary key |
| `code` | varchar(6) | Not null, unique, exact-length/alphabet check |
| `status` | varchar(16) | Check: `lobby`, `initialized`, `closed` |
| `host_player_id` | UUID, nullable | Part of a deferrable composite FK to `room_players(room_id, id)`; nullable for no-host |
| `room_revision` | bigint | Not null, default `0`, check `>= 0` |
| `active_player_count` | smallint | Not null, default `0`, check `0 <= active_player_count <= 8` |
| `created_at` | timestamptz | Not null |
| `initialized_at` | timestamptz, nullable | Set on first initialization; never cleared |
| `closed_at` | timestamptz, nullable | Set only when status becomes closed |

Room code constraints:

- Unique index/constraint on `code` using case-insensitive behavior or normalized uppercase storage.
- Check exact length and characters:
  - alphabet `ABCDEFGHJKLMNPQRSTUVWXYZ23456789`;
  - exactly six characters.
- API input is normalized uppercase before lookup.

Timestamp constraints:

- `lobby`: `initialized_at IS NULL` and `closed_at IS NULL`.
- `initialized`: `initialized_at IS NOT NULL` and `closed_at IS NULL`.
- `closed from lobby`: `initialized_at IS NULL` and `closed_at IS NOT NULL`.
- `closed from initialized`: `initialized_at IS NOT NULL` and `closed_at IS NOT NULL`.
- A room may not leave `closed`; transition triggers enforce this.
- `initialized_at` may not be cleared or moved to an earlier value.

Recommended table check:

```sql
CHECK (
  (status = 'lobby' AND initialized_at IS NULL AND closed_at IS NULL)
  OR (status = 'initialized' AND initialized_at IS NOT NULL AND closed_at IS NULL)
  OR (status = 'closed' AND closed_at IS NOT NULL)
)
```

Additional transition enforcement can be implemented by a PostgreSQL trigger rather than an SQLAlchemy-only state guard.

Active-player counter integrity:

- Ordinary database roles must not have `INSERT` or `UPDATE` column privileges for `rooms.active_player_count`.
- A `BEFORE INSERT` trigger on `rooms` rejects a supplied active-player count that is not `0`.
- Do not implement a `BEFORE UPDATE OF active_player_count` trigger that compares `NEW.active_player_count` to `COUNT(*)` of `room_players`. Under concurrent child-row changes, that count can observe a statement/snapshot mismatch and is not a safe synchronization mechanism for the counter.
- The counter is maintained only by a `SECURITY DEFINER` trigger function owned by a migration/database maintenance role. The function updates the column through the room-row delta path and has the required column update privilege.
- Direct SQL by ordinary roles is denied by column privileges. Ordinary roles must not own or receive `TRUNCATE`, `INSERT`, or `UPDATE` privileges that permit independent counter manipulation.
- Direct SQL on `room_players` can only change the counter through the AFTER trigger maintained delta, because ordinary roles cannot change `rooms.active_player_count` directly.

### 2.3 `room_players`

Recommended shape:

| Column | Type | Requirement |
|---|---|---|
| `id` | UUID | Primary key |
| `room_id` | UUID | Not null, FK to `rooms.id` |
| `kind` | varchar(8) | Check `human` or `ai` |
| `display_name` | varchar(20) | Server-fallback, trimmed |
| `slot` | smallint | Check `1 <= slot <= 8` |
| `join_order` | bigint | Not null |
| `presence` | varchar(16) | Check `connected`, `reconnecting`, `left` |
| `is_host` | boolean | Not null |
| `reconnect_token_hash` | bytea or char(64) | Humans only; AI always null |
| `reconnect_grace_expires_at` | timestamptz, nullable | Set on disconnection |
| `last_seen_at` | timestamptz, nullable | Server presence timestamp |
| `roster_locked_at` | timestamptz, nullable | Set for locked initialized roster |
| `left_at` | timestamptz, nullable | Set for departed/expired players |
| `created_at` | timestamptz | Not null |

Constraints:

- Unique constraint on `room_players(room_id, id)` for the composite host foreign key;
- Composite FK to ensure the host player belongs to the same room is enforced by the host relationship.
- Check display names have nonzero length after trimming and at most 20 characters.
- Check AI `reconnect_token_hash IS NULL`.
- Check human connected/reconnecting presence has a non-null `reconnect_token_hash`.
- Check human left presence has a NULL `reconnect_token_hash`.
- Check `left_at` consistency with `presence = left`.
- Check AI cannot be host.
- Check reconnecting humans have a non-null grace deadline.
- Check departed or left humans have no active reconnect credential and no `is_host = true`.

Indexes:

- Unique `(room_id, join_order)`.
- Partial unique active slot: `(room_id, slot)` where `presence != 'left'`.
- Partial unique host: `(room_id)` where `is_host = true`.
- Index `(room_id, presence)`.
- Index `(presence, reconnect_grace_expires_at)` for reconciliation.
- Index `(room_id, kind, presence)`.

An initialized room's slot must remain reserved for non-departed locked players. Its existing slot must not be reused even if the player is reconnecting or left; the player becomes `left` but initialized roster identity/slot are not removed or reassigned.

The active slot uniqueness and initialized-roster rules require a database trigger in addition to the partial unique index:

- Lobby join/AI allocation can insert only if room status is `lobby`.
- Any row insert/delete while room status is `initialized` is rejected.
- Updating immutable fields (`room_id`, `kind`, `slot`, `join_order`, `id`) is rejected after initialization.
- Display-name update is rejected after initialization.
- Presence/host/grace/departure updates remain allowed after initialization.
- AI removal is allowed only in lobby.

### 2.4 Maximum-Eight-Player Enforcement

Implement both:

- application lock/check under the room row transaction;
- a PostgreSQL AFTER INSERT / AFTER UPDATE / AFTER DELETE trigger on `room_players` maintains `rooms.active_player_count`.
- For INSERT, the trigger applies `+1` only when `NEW.presence != 'left'`.
- For UPDATE, the trigger applies `-1` when `OLD.presence != 'left' AND NEW.presence = 'left'`, `+1` for a transition from `left` to active, and `0` when presence remains active or left.
- For DELETE, the trigger applies `-1` only when `OLD.presence != 'left'` (while initialized-room direct deletion remains prohibited by the separate immutability trigger).
- The trigger first locks the parent room row, then atomically updates:
  `rooms.active_player_count = rooms.active_player_count + delta`, returning the resulting count.
- If the resulting count is greater than eight or less than zero, raise an exception and roll back the triggering statement/transaction.
- The active count check and room-row lock prevent direct SQL writes and application writes from overcommitting the room.
- Counter maintenance runs through a `SECURITY DEFINER` PostgreSQL function owned by the migration/database maintenance role. The migration grants ordinary application roles no `INSERT` or `UPDATE` privilege on `rooms.active_player_count`; the maintenance function has the required column update privilege and performs only the room-row lock plus delta update.
- The SECURITY DEFINER function must use `SET search_path = pg_catalog` and schema-qualify every table/function/type reference, for example `public.rooms` and `pg_catalog.clock_timestamp()`. It must not rely on an attacker-influenced search path or unqualified objects.
- Revoke `EXECUTE` on the maintenance function from `PUBLIC`; grant `EXECUTE` only to the migration-maintenance role unless a trigger execution requirement explicitly needs the application role. Application roles must not be able to invoke the function directly as a standalone SQL function.
- The delta trigger is the sole supported mutation path for `rooms.active_player_count`. No COUNT(*) validation trigger is used, because a COUNT(*) can observe an isolation/snapshot mismatch for concurrent child-row changes and can reject legitimate operations.

This strategy is stronger than a trigger that scans active rows after an update:

- The parent-room update serializes every active-count change across concurrent transactions.
- Under PostgreSQL `READ COMMITTED`, a transaction that waits on the room row sees the latest committed `active_player_count` when it updates it.
- Under `REPEATABLE READ` or `SERIALIZABLE`, the parent-row update conflict is detected and one transaction is aborted rather than allowing a stale snapshot to commit a ninth player.
- An active-to-left update decrements the counter and is never rejected for a count that uses the old row as active.
- INSERT and UPDATE trigger logic applies to direct SQL writes as well as application writes.

For lobby grace expiry, presence becomes `left`, so a lobby slot is no longer active. For initialized rooms, insertion is forbidden and the slot does not become reusable.

No AI player may replace a departed player after initialization.

TRUNCATE protection:

- The migration may transfer ownership of `rooms` and `room_players` to a dedicated migration/maintenance role.
- Revoke `TRUNCATE` on `room_players` and `rooms` from every ordinary application and runtime database role.
- `TRUNCATE room_players` bypasses row-level AFTER DELETE triggers, so it must not be executable by ordinary application roles.
- No supported application operation may truncate player rows; leave/grace expiry/room cleanup use row DELETE or presence updates.
- A trusted maintenance role may perform an audited TRUNCATE only with an explicit room-counter reconciliation, but ordinary application roles must not have that privilege.

### 2.5 Host and No-Host State

The host relationship uses:

- `rooms.host_player_id` nullable;
- `room_players(room_id, id)` has a unique constraint;
- a deferrable composite foreign key from `(rooms.id, rooms.host_player_id)` to `(room_players.room_id, room_players.id)`;
- `room_players.is_host` boolean;
- partial unique index for at most one host row;
- a database-enforced deferred constraint trigger or equivalent PostgreSQL mechanism for host consistency.

Valid host states:

- exactly one connected/reconnecting human is host; or
- `host_player_id IS NULL` and no row has `is_host = true` temporarily.

Host during grace:

- retain `host_player_id`;
- host row may remain `presence = reconnecting`;
- no no-host state is required solely because the host is disconnected.

Host expiry or voluntary departure:

- set host row `left`;
- select oldest `connected` human by `join_order`;
- set exactly one host or null.

No-host state is valid only with no eligible connected human. It is not a room status.

The composite host relationship requires `room_players(room_id, id)` to be unique. This is a deferrable constraint so room creation and circular host assignment can be completed in the same transaction:

1. insert the room;
2. insert the creator player;
3. set `rooms.host_player_id` to the creator player ID;
4. set `room_players.is_host = true` for that player;
5. validate/commit both fields together.

At every host mutation, enforce a database invariant after the transaction's mutations are complete:

- if `rooms.host_player_id IS NULL`, no `room_players` row for that room may have `is_host = true`;
- if `rooms.host_player_id IS NOT NULL`, exactly one `room_players` row in that room must match the host player ID and have `is_host = true`;
- the matching player must be human and connected/reconnecting within grace;
- a left player cannot have `is_host = true` or be referenced by `rooms.host_player_id`.

Implement this invariant as a deferrable constraint trigger (for example, `AFTER INSERT OR UPDATE OR DELETE` on `room_players`, plus `AFTER INSERT OR UPDATE` on `rooms`, created `DEFERRABLE INITIALLY DEFERRED`) or another PostgreSQL mechanism that executes after all host-related writes in the transaction. The circular composite foreign key is also deferrable. Direct SQL writes cannot commit inconsistent room/player host representations; an inconsistent transaction fails at commit-time trigger validation. No application-only transaction invariant is sufficient.

### 2.6 Credentials

Reconnect credentials:

- cryptographically random opaque values;
- store only cryptographic hashes;
- hash must not be logged or returned in snapshots;
- clear or invalidate hash on voluntary departure, grace expiry, or room closure;
- creation/join/reconnect return raw credentials only to the authorized human creation/join response.

Database constraints must require:

- human players with `presence IN ('connected', 'reconnecting')` have a non-null `reconnect_token_hash`;
- human players with `presence = 'left'` have a NULL `reconnect_token_hash`;
- AI players always have a NULL `reconnect_token_hash`, regardless of presence/removal state.

The room or player mutation that performs voluntary departure or grace expiry must atomically set human presence to `left`, set `reconnect_token_hash = NULL`, and clear/set `left_at` consistently. This invalidation is compatible with the presence constraint and must not require a transitional human-left row to retain a credential.

The credential remains valid until:

- voluntary departure;
- grace expiry;
- room closure.

### 2.7 `room_ws_tickets`

Recommended shape:

| Column | Type | Requirement |
|---|---|---|
| `id` | UUID | Primary key |
| `room_id` | UUID | FK to `rooms.id` |
| `player_id` | UUID | Player side of the composite FK to `room_players(room_id, id)` |
| `connection_session_id` | UUID | Logical connection attempt/session |
| `ticket_hash` | bytea or char(64) | Unique; raw ticket never stored |
| `expires_at` | timestamptz | Not null |
| `used_at` | timestamptz, nullable | Set atomically on consumption |
| `created_at` | timestamptz | Not null |

Constraints:

- unique ticket hash;
- a unique constraint on `room_players(room_id, id)` is present because it is referenced by the ticket composite FK;
- composite foreign key `room_ws_tickets(room_id, player_id) -> room_players(room_id, id)`;
- this room/player composite FK ensures the player belongs to the same room as the ticket;
- expires-at check or application validation;
- one room/player/connection session ticket may be consumed once.

Atomic consumption should use a conditional update:

```sql
UPDATE room_ws_tickets
SET used_at = clock_timestamp()
WHERE ticket_hash = :hash
  AND room_id = :room_id
  AND player_id = :player_id
  AND connection_session_id = :connection_session_id
  AND used_at IS NULL
  AND expires_at > clock_timestamp()
RETURNING id;
```

Before issuing the ticket, the client generates or receives a server-generated logical `connection_session_id` and includes it in the HTTPS ticket exchange. The same session ID must be supplied by the WebSocket connection attempt through the approved browser-safe handshake representation. It is not a backend process or instance ID.

Any backend instance may execute this update. PostgreSQL row/condition locking ensures exactly one instance updates. The update also validates `connection_session_id`, so a ticket presented by any other logical connection or session is rejected. Wrong room, wrong player, wrong session, expired, or consumed tickets produce distinct stable errors.

### 2.8 `room_presence_sessions`

Use this table to support multiple simultaneous WebSockets:

| Column | Type |
|---|---|
| `id` | UUID |
| `room_id` | UUID |
| `player_id` | UUID |
| `connection_session_id` | UUID |
| `connected_at` | timestamptz |
| `disconnected_at` | timestamptz, nullable |
| `lease_expires_at` | timestamptz, nullable while disconnected |
| `last_heartbeat_at` | timestamptz, nullable |

Constraints:

- composite room/player foreign keys;
- index `(room_id, player_id, disconnected_at)`;
- index `(lease_expires_at)` for stale-session reconciliation;
- a valid active session requires `disconnected_at IS NULL` and `lease_expires_at IS NOT NULL`;
- a disconnected session requires `disconnected_at IS NOT NULL` and should have `lease_expires_at IS NULL`;
- lease refresh and expiration use PostgreSQL `clock_timestamp()` after the room-scoped lock;
- stale-session reconciliation must not depend on backend-instance memory or process liveness.
- one active row per logical session.

Presence must remain `connected` while at least one active presence-session row is valid: `disconnected_at IS NULL` and `lease_expires_at > PostgreSQL clock timestamp`.
The final socket close or expiration of the player's final valid active session triggers `reconnecting` plus a PostgreSQL grace deadline.


### 2.9 Revision and Mutation Transactions

Every mutating room operation:

1. begin transaction;
2. select room by code/id with `FOR UPDATE`;
3. validate room state and server-side authorization;
4. modify player/presence/host/status;
5. increment `room_revision` exactly once;
6. write a notification event/row if required;
7. execute `pg_notify()` within the same transaction with the minimal event payload;
8. commit.

PostgreSQL delivers `pg_notify()` notifications only after the transaction commits. A notification is not delivered if the transaction rolls back. Event forwarding is therefore post-commit at delivery time, not a separate commit-then-notify sequence. Snapshot GET remains the authoritative recovery mechanism for missed, duplicated, or out-of-order delivery.

Idempotent initialization and repeated presence/disconnect operations must not increment revision twice.

---

## 3. Backend Implementation

### 3.1 Database Models

Add `backend/app/models/room.py`.

Responsibility:

- SQLAlchemy mappings for rooms, room players, tickets, presence sessions;
- constraints and indexes matching the migration;
- typed relationship fields where useful.

Dependencies:

- `app.core.database.Base`;
- no auction or valuation imports;
- no bid, credit, timer, or AI strategy fields.

Implementation order:

1. migration;
2. room and player models;
3. ticket/presence models;
4. unit constraints and relationship checks.

### 3.2 Pydantic Schemas

Add `backend/app/schemas/room.py`.

Include:

- create/join/display-name/reconnect/ticket request models;
- room snapshot;
- player snapshot;
- host state;
- room initialization response;
- stable error envelope;
- WebSocket event envelope;
- validation for room code, UUIDs, display names, and enum values.

Display name rules:

- trim;
- max 20 characters;
- fallback `Player-<short server-generated identifier>`;
- fallback applied by the server, not the client.

Reconnect and ticket values must never appear in snapshot or broadcast models.

### 3.3 Room Service

Add `backend/app/services/room.py`.

Responsibility:

- transaction boundaries;
- room code lookup;
- room creation;
- join;
- leave;
- AI add/remove;
- display-name edit;
- initialization;
- reconnect;
- host transfer;
- grace reconciliation;
- stale presence-session lease reconciliation;
- snapshot assembly;
- revision/event creation.

The service must contain no HTTP/WebSocket transport logic. Routers translate transport requests into service calls.

Recommended internal operations:

- `_lock_room(code_or_id)`;
- `_validate_room_code`;
- `_allocate_slot`;
- `_allocate_join_order`;
- `_elect_host`;
- `_enter_no_host`;
- `_expire_player_grace`;
- `_invalidate_reconnect_credential`;
- `_increment_revision`;
- `_snapshot`.

No room mutation should bypass this service.

### 3.4 Room Code Generation

Generate cryptographically secure random values from the explicit alphabet:

`ABCDEFGHJKLMNPQRSTUVWXYZ23456789`

Requirements:

- exactly six characters;
- uppercase normalized;
- database unique constraint;
- bounded collision retry;
- no fallback to an existing room code.

Collision handling:

- generate candidate;
- insert in transaction;
- retry a bounded count on unique violation;
- fail cleanly if exhausted.

### 3.5 Player Identity and Slot Allocation

- UUID player IDs generated server-side.
- stable slot 1–8;
- join order server-assigned monotonically.
- lowest available slot under room lock;
- lobby players considered active if presence is `connected` or `reconnecting`;
- left human and removed AI are inactive;
- initialized left human retains the locked roster slot and identity but is not inserted/deleted.

AI display names are server-generated and stable after initialization.

### 3.6 Join and Voluntary Leave

Join:

- room must be lobby;
- room lock before active count/slot check;
- reject full/closed/initialized;
- allocate lowest slot;
- issue reconnect credential;
- increment revision once.

Leave:

- authorize through reconnect credential or active socket session;
- ignore client-supplied player ID for authorization;
- lobby leave frees slot and marks human left;
- last lobby human leaves closes room even if AI remains;
- initialized leave marks player left and preserves roster identity/slot;
- host leave triggers oldest connected human election or no-host.

### 3.7 AI Management

- host credential only;
- lobby only;
- add to lowest available slot;
- remove by server player ID only in lobby;
- enforce active count <= 8;
- no AI add/remove after initialization;
- no automatic fill.

### 3.8 Host Election and Transfer

Election is server-authoritative:

- select oldest `connected` human by `join_order`;
- never select reconnecting, left, or AI;
- update room and player is-host atomically;
- no-host if no eligible human.

Host restoration:

- only before grace expiry;
- only if player is still host identity;
- set player connected and retain host.

Expired host:

- mark left;
- invalidate credential;
- elect oldest connected human or no-host.

Voluntarily departed host:

- mark left;
- invalidate credential;
- cannot reconnect or reclaim host.

### 3.9 Presence Management

Use `room_presence_sessions` or an equivalent PostgreSQL-backed session record:

- ticket consumption or authorized reconnect creates/activates session;
- set an initial `lease_expires_at` derived from a server-configured WebSocket lease duration;
- refresh `lease_expires_at` and `last_heartbeat_at` only from authenticated server-side WebSocket ping/pong or heartbeat handlers;
- HTTP heartbeat must never create, refresh, or restore presence;
- heartbeat refresh is conditional at the database row level:
  - verify matching room/player/connection-session ID;
  - require `disconnected_at IS NULL`;
  - require `lease_expires_at > clock_timestamp()` before extending the lease;
  - set `lease_expires_at` and `last_heartbeat_at` in the same room/player transaction.
- socket close closes session;
- presence remains connected while at least one active session exists with `disconnected_at IS NULL` and an unexpired `lease_expires_at`;
- delayed heartbeat processing must refresh only the matching live session and only if it has not already been marked disconnected or expired;
- final close sets reconnecting and grace deadline;
- HTTP heartbeat never sets connected presence.

All presence transitions mutate room revision? The specification requires snapshot and presence events but does not specify revision for every presence update. Plan: presence/session changes that produce visible lobby state increment room revision exactly once per committed mutation. Repeated same-state heartbeat/disconnect must be idempotent and not increment.

### 3.10 Reconnection and Grace Enforcement

Reconnect transaction sequence:

1. begin transaction;
2. lock room row with `SELECT ... FOR UPDATE`;
3. lock/validate player row and credential hash;
4. evaluate deadline using PostgreSQL `clock_timestamp()` after lock acquisition;
5. if expired:
   - mark player left;
   - clear/invalidate credential;
   - set `left_at`;
   - perform lobby closure or host transfer;
   - increment revision;
   - commit and reject with `RECONNECT_EXPIRED`;
6. if valid:
   - reclaim exact player/slot;
   - set connected only after authorized socket/session establishment;
   - issue ticket as needed;
   - restore host if appropriate;
   - increment revision once if presence/host changed.

Do not use `CURRENT_TIMESTAMP` or `now()` for grace evaluation. `now()` is transaction-start time and can be stale after lock waiting.

For a periodic reconciler:

- scan expired reconnecting/grace rows and stale active presence-session leases;
- lock each room;
- recheck under `clock_timestamp()`;
- atomically mark expired sessions disconnected and clear or expire their leases;
- when no valid active session remains for the player, apply the same atomic reconnecting/grace-start or grace-expiry service.
- evaluate "no valid active session" with `disconnected_at IS NULL AND lease_expires_at > clock_timestamp()` under the room lock;
- an on-request reconnect must apply expiry even if reconciler has not run.

### 3.11 Room Initialization

Initialization service:

- require lobby state;
- require current host credential;
- lock room;
- count active players;
- require at least one connected human;
- ignore reconnecting humans as connected;
- lock all non-departed humans and all AI present;
- set status initialized;
- set initialized_at;
- increment revision;
- do not add AI or copy valuation state.

No player insert/delete or immutable slot mutation after initialization.

### 3.12 REST API

Extend `backend/app/main.py` with the room and WebSocket routers.

Route exact names remain to be finalized. Proposed routes preserve approved operations:

- `POST /api/rooms`
- `GET /api/rooms/{code}`
- `POST /api/rooms/{code}/join`
- `POST /api/rooms/{code}/reconnect`
- `DELETE /api/rooms/{code}/players/me`
- `PATCH /api/rooms/{code}/players/me/display-name`
- `POST /api/rooms/{code}/ws-ticket`
- `POST /api/rooms/{code}/players/ai`
- `DELETE /api/rooms/{code}/players/ai/{player_id}`
- `POST /api/rooms/{code}/initialize`
- `POST /api/rooms/{code}/heartbeat`
- `GET /api/ws/rooms/{code}`

Before implementation, settle:

- exact route casing and names;
- reconnect credential/ticket HTTP header format;
- browser-safe WebSocket ticket handshake representation.

The implementation must not expose raw credential/ticket values in room snapshots or WebSocket broadcasts.

### 3.13 Error Handling and Authorization

Use a stable Pydantic error envelope and HTTP status mapping:

- 400 invalid request
- 403 host required
- 403 invalid reconnect credential
- 404 room not found
- 409 room full
- 409 room not lobby
- 409 already initialized
- 409 player not active
- 409 reconnect expired
- 401/403 ticket invalid/expired/mismatch/consumed
- 410 room closed
- 429 rate limited

No `CANNOT_LEAVE_LAST_HUMAN` code; last-human voluntary leave succeeds and closes the lobby.

Authorization derives from:

- reconnect credential hash;
- active room-bound session;
- host state stored in PostgreSQL.

Never trust client player IDs or host flags for authorization.

### 3.14 Notifications

Add `backend/app/services/room_notifications.py`.

- listen to `pokedraft_room_events`;
- execute `pg_notify('pokedraft_room_events', '<minimal payload>')` inside each mutating room transaction;
- rely on PostgreSQL to deliver the notification only after that transaction commits;
- include `room_id`, `room_revision`, `event_id`, `event_type`, `timestamp`;
- never include credentials, hashes, or raw tickets;
- forward to local WebSocket connections only.

The app lifespan can attach asyncpg LISTEN/NOTIFY receiver and start the reconciliation task. Listener state must not store authoritative room state.

---

## 4. Concurrency and Transaction Design

### 4.1 Concurrent Joins

Both requests begin transactions, lock the room row, and then check room status and active-player count. Only the first can allocate a slot where the second may see committed state. PostgreSQL room-row serialization plus the maintained `rooms.active_player_count` delta trigger and partial unique active-slot index provides hard enforcement.

The trigger updates the counter after each child-row insert/update/delete. No COUNT(*) invariant is evaluated in the room update path. Direct counter updates are blocked by column privileges and direct TRUNCATE of `room_players` is blocked by table privileges.

### 4.2 Slot Allocation and Reuse

The room lock serializes join, AI allocation, grace expiry, leave, and reconnect. Lobby slot reuse occurs only after presence becomes left or the player voluntarily departs. `left` removes active status but can retain an initialized identity. The expired player cannot issue reconnect for its old slot.

### 4.3 Reconnect Versus Grace Expiry

Reconnect transaction:

1. locks room;
2. validates credential/player;
3. compares with `clock_timestamp()`;
4. atomically expires or reconnects.

If another transaction reconciles grace first, reconnect observes left and fails. If reconnect wins before deadline, it restores connected presence and the grace path must not subsequently expire.

### 4.4 Reconnect Versus Slot Reuse

Slot reuse and reconnect are both serialized on the room lock. If expiry wins, credential becomes invalid and slot can be reused. Reconnect then fails. If reconnect wins, grace is preserved and slot remains occupied.

### 4.5 Host Transfer

Host transfer occurs inside the same room lock transaction as departure, grace expiry, or reconnect. It elects oldest connected human or enters no-host. Host restoration is a reconnect-only operation within grace.

### 4.6 AI Allocation and Removal

AI operations lock room, require lobby host, and check count/slot. AI removal sets presence left in lobby, freeing slot. Initialized AI updates are forbidden.

### 4.7 Initialization

Initialization locks room and player rows consistently, validates host and active connected-human count, sets status/timestamps, locks roster, and increments revision once.

No join or AI mutation can race initialization because room lock serializes those operations.

### 4.8 Ticket Consumption Across Instances

Ticket consumption uses a conditional PostgreSQL update with hash, room, player, logical connection-session ID, expiry, and unused predicates. Two instances attempt the update, one affected row exactly once, the other sees no row. A request carrying the ticket with a different logical session ID sees no row and is rejected. No instance-affinity or distributed lock is needed.

### 4.9 Critical Lock-Wait Test

Test:

- transaction A starts and locks a room player/room for a controlled delay;
- transaction B starts before the reconnect deadline;
- transaction B waits on the room lock;
- the deadline passes;
- transaction A releases;
- transaction B acquires the lock;
- B evaluates `clock_timestamp()` post-lock and marks expired/left, invalidates credential, handles host/closure, and rejects reconnect.

This proves lock acquisition precedes deadline evaluation and prevents stale transaction-start timestamps.

---

## 5. WebSocket Architecture

### 5.1 Ticket Issuance

- client supplies reconnect credential over HTTPS;
- backend validates room/player/expiry;
- client obtains or creates a random logical `connection_session_id` for the one connection attempt;
- backend validates that the session ID is a valid UUID and binds it to the ticket exchange;
- backend creates a random ticket;
- stores only a ticket hash with room/player/connection-session/expires-at;
- returns raw ticket once, memory-only to frontend;
- TTL 30 seconds default, server-configurable.

### 5.2 Browser-Safe Handshake

The exact handshake mechanism is an unresolved spec decision. Implementation must not place credentials/tickets in:

- the WebSocket URL;
- browser history;
- access-log fields;
- room snapshots;
- broadcasts.

During implementation, select the approved browser-safe mechanism before coding. It must be room/player-bound and no secret.

### 5.3 Ticket Consumption

Any backend instance may validate. Atomic PostgreSQL update is authoritative. Reject:

- expired;
- used;
- wrong room;
- wrong player;
- wrong logical connection/session;
- unknown hash.

The consuming handshake must carry the same `connection_session_id` used in the HTTPS ticket exchange. The atomic conditional update includes it in the predicate; a missing or mismatched session ID cannot consume the ticket.

### 5.4 Presence Sessions

On successful ticket consumption:

- create/activate one `room_presence_sessions` row with a server-set `lease_expires_at`;
- register the logical connection session ID and set `last_heartbeat_at` to PostgreSQL time;
- mark player connected if no other active sessions conflict;
- do not count HTTP activity as presence.

On socket close:

- close the matching session and clear/expire its lease;
- reconcile whether any valid active session remains for the player;
- if no active session remains, set reconnecting and grace deadline;
- if host, retain host identity during grace;
- if final lobby human, grace closure remains pending until expiry.

When a backend instance crashes:

- its socket-close handler does not run;
- the presence reconciler observes `lease_expires_at <= clock_timestamp()`;
- it atomically marks stale sessions disconnected/expired and clears their leases;
- it checks all remaining session rows for that room/player;
- only when no valid active session remains does it set presence to reconnecting and start grace.

Heartbeat refresh:

- only authenticated WebSocket ping/pong or server heartbeat handlers may refresh a session lease;
- refresh operations are conditional on matching room/player/connection-session ID and `disconnected_at IS NULL`;
- refresh must also require `lease_expires_at > clock_timestamp()` so an expired session cannot be revived by a delayed pong;
- stale heartbeat/late pong processing must not revive a session that reconciliation already expired or disconnected;
- a delayed refresh must not extend presence after a successful reconnect/grace transition if it is tied to an obsolete logical session.

Heartbeat refresh SQL is conditional rather than a blind update:

```sql
UPDATE room_presence_sessions
SET
  lease_expires_at = clock_timestamp() + :lease_interval,
  last_heartbeat_at = clock_timestamp()
WHERE room_id = :room_id
  AND player_id = :player_id
  AND connection_session_id = :connection_session_id
  AND disconnected_at IS NULL
  AND lease_expires_at > clock_timestamp();
```

The result must be checked. If no row is updated, the heartbeat is stale and must not change player presence or grace state.

Multiple sockets use one human player and remain connected until the last session closes.

### 5.5 Events

Event types:

- `room.snapshot`
- `room.player_joined`
- `room.player_left`
- `room.presence_changed`
- `room.host_changed`
- `room.initialized`
- `room.closed`
- `room.error`

Event revision:

- monotonic per room;
- exactly one increment per committed mutation;
- event payload includes revision/event ID but no secrets;
- duplicate/out-of-order event handling falls back to snapshot.

### 5.6 PostgreSQL NOTIFY Delivery

- transaction writes/updates data;
- execute `pg_notify('pokedraft_room_events', '<minimal payload>')` inside the same transaction;
- PostgreSQL delivers the notification only after the transaction commits;
- notifications for rolled-back transactions are not delivered;
- all backend instances receive and forward relevant events to local sockets;
- clients use snapshot GET on missed or stale revision.

NOTIFY delivery loss is tolerated because snapshot endpoint is authoritative.

### 5.7 Close Codes

Exact close codes/reasons remain unresolved. Implementation must use stable application reasons and not leak credentials or SQL details. Until approved, do not hard-code a public close-code matrix.

---

## 6. Frontend Implementation

### 6.1 Room Types and API Client

Add `frontend/src/types/room.ts` and `frontend/src/api/roomClient.ts`.

Types:

- room snapshot;
- room status;
- player kind/presence/host;
- ticket issuance response;
- WebSocket event envelope;
- stable error shape.

Client operations follow existing browser `fetch` pattern and include `AbortSignal` where applicable.

### 6.2 Create and Join Interfaces

Create:

- optional display-name field;
- create request;
- show room code and lobby;
- keep reconnect credential only in secure memory for reconnect/ticket operations.

Join:

- normalize room code to uppercase;
- validate exact alphabet client-side as UX, with backend authoritative validation;
- join and enter lobby.

### 6.3 Lobby and Roster

Reuse:

- `Card`;
- `Button`;
- `StatusPill`;
- `StateBanner`.

Display:

- room code/status/revision;
- human/AI players;
- slot;
- presence;
- host badge;
- active human/AI counts.

AI and host controls are rendered only for the snapshot-confirmed host.

### 6.4 Display-Name Editing

- optional field;
- trim to 20 characters;
- fallback is server-generated;
- hide/disable editing when room status is not lobby.

### 6.5 WebSocket Management

Add `useRoomSocket`.

Responsibilities:

- exchange reconnect credential for ticket over HTTPS;
- keep ticket memory-only;
- open WebSocket using approved browser-safe handshake;
- subscribe to snapshot/events;
- handle close/reconnect;
- never persist credential/ticket in local storage, session storage, browser history, or URL.

On reconnect:

- call reconnect endpoint;
- obtain a new ticket;
- reopen socket;
- reconcile snapshot.

### 6.6 Snapshot Synchronization

- use snapshot as source of truth;
- compare revisions;
- ignore stale/duplicate/out-of-order events;
- fetch snapshot after reconnect, missed event, or WebSocket close;
- replace, do not merge, lobby state on snapshot.

### 6.7 Initialization UI

- host-only initialization confirmation;
- require at least one connected human according to server response;
- on success show initialized/locked roster state;
- hide AI add/remove and display-name controls;
- do not add auction controls or behaviors.

### 6.8 App Integration

Integrate a room/lobby mode into `App.tsx` alongside existing catalog and valuations. Preserve existing tabs and health behavior.

---

## 7. Testing Strategy

### 7.1 Unit Tests

Create isolated tests for:

- room-code alphabet/length/normalization;
- collision retries;
- lowest available slot;
- join order;
- room transition validation;
- active roster calculation;
- host-only authorization;
- host election;
- temporary no-host;
- host restoration/expiry/departure;
- display-name trimming/fallback;
- grace deadline helpers;
- credential and ticket hashing;
- Pydantic schemas;
- ticket wrong-room/wrong-player/wrong-session/expired/used validation;
- no client player/host trust;
- automatic AI filling during room creation;
- atomic replacement of the lowest-slot AI when a human joins a full lobby;
- no automatic AI filling during initialization or reconciliation.

No live PostgreSQL server is required for unit tests.

### 7.2 PostgreSQL Integration Tests

Run all integration tests against `pokedraft_test`.

Required:

- migration upgrade/downgrade;
- code uniqueness and collision constraints;
- same-room composite host foreign key and host/is-host consistency;
- direct SQL host inconsistency is rejected by the deferred database invariant;
- tickets with mismatched room/player pairs are rejected by the composite foreign key;
- direct SQL writes cannot exceed eight due to parent-row-locking trigger;
- direct SQL attempts to set `rooms.active_player_count` to a different value are rejected by column privileges;
- direct SQL attempts to insert a room with a non-zero `active_player_count` are rejected;
- direct SQL updates of `rooms.active_player_count`, even to the current value, are denied for ordinary roles;
- ordinary application role attempts `TRUNCATE room_players` and `TRUNCATE rooms` are rejected by privilege restrictions;
- a maintenance-role-only TRUNCATE test, if performed, must demonstrate or run explicit counter reconciliation and is not an ordinary supported application path;
- active-to-left updates reduce the resulting count and are not rejected;
- replacement lobby slot inserts count the inserted row as active and respect the parent-room lock;
- genuine two-session concurrent direct SQL over-allocation test:
  - start with seven active players;
  - open two independent transactions;
  - transaction A inserts the eighth active player and updates the parent room count;
  - transaction B concurrently attempts the ninth active player;
  - wait for transaction A to commit/rollback deterministically;
  - assert exactly one transaction can commit and the resulting active count never exceeds eight;
  - repeat under READ COMMITTED and, if supported by the test harness, REPEATABLE READ/SERIALIZABLE to confirm stale snapshots cannot commit a ninth player;
- genuine two-session concurrent DELETE test:
  - hold the parent room row in transaction A while transaction B waits;
  - delete active players in one or both transactions;
  - verify active count decrements exactly once per resulting room-player transition and no stale snapshot restores or increases the wrong count;
- genuine two-session active-to-left transition test:
  - hold the parent room row before the transition;
  - a waiting transaction changes active presence to `left`;
  - verify the resulting count decrements exactly once and an active replacement insert can proceed only after the serialized parent lock and with the resulting count <= 8;
- credential hash presence constraints for connected/reconnecting/left humans and AI;
- room creation/creator host;
- eight-player limit;
- concurrent join slot allocation;
- AI lobby add/remove;
- AI prohibited after initialization;
- display-name lobby-only behavior;
- initialization with no/only-reconnecting humans;
- initialization with one connected human;
- initialized roster immutability;
- join prohibited after initialization;
- voluntary host/non-host departure;
- grace expiry/host transfer;
- lobby last-human close;
- initialized last-human no-host without auction behavior;
- reconnect exact player/slot;
- slot reuse after expiry;
- credential invalidation;
- no-host reconnect resolution;
- timestamp constraints;
- stale revision handling;
- multi-session independent database mutation ordering.
- stale presence-session lease expiry and backend-instance-failure simulation;
- final valid session expiry transitions the player to reconnecting and starts grace;
- a surviving valid session prevents reconnecting/grace start;
- stale pong cannot extend or revive a session after expiry;
- stale/delayed heartbeat cannot revive an expired or disconnected session;
- stale session reconciliation races with successful reconnect without restoring old presence;

### 7.3 Critical Reconnect Lock-Wait Test

Implement a controlled two-session test:

1. Set a player's grace deadline to a known near-future/past timestamp.
2. Transaction A starts and acquires/holds the room lock.
3. Transaction B starts before the deadline and waits for the room lock.
4. Let wall-clock time pass beyond the deadline.
5. Release A.
6. B acquires lock and evaluates with `clock_timestamp()`.
7. Assert it atomically sets player left, invalidates credential, performs host transfer/closure if required, and rejects reconnect.

Assert the test would fail if `now()` or `CURRENT_TIMESTAMP` were used.

### 7.4 Ticket Concurrency Tests

- issue one ticket;
- concurrently consume it from independent database sessions;
- exactly one succeeds;
- wrong room, wrong player, and wrong logical session fail;
- expired and already consumed fail;
- ticket can be consumed by any backend instance using PostgreSQL state;
- no ticket hash or raw ticket appears in logs/broadcast/snapshot.

### 7.5 WebSocket Integration Tests

- ticket exchange over HTTPS;
- valid unused ticket connection;
- invalid/expired/consumed ticket rejection;
- wrong-room/wrong-player/wrong-session rejection;
- simultaneous use across instances;
- snapshot on connection;
- join/presence/host/init/close events;
- backend-instance crash without close handler expires stale session leases;
- multiple simultaneous sessions keep presence connected until the final valid lease expires;
- stale pong/heartbeat is rejected after session expiry or successful reconnect;
- no credential leakage;
- multiple sockets one player;
- heartbeat refresh is conditional and stale session/pong refresh affects no player state;
- final socket close begins grace;
- missed-event snapshot recovery;
- invalid mutation intents rejected.
- commit delivers mutation notification exactly once;
- transaction rollback does not deliver a room notification;

### 7.6 Frontend Tests

- create/join;
- room code normalization;
- lobby roster;
- human/AI distinction;
- host-only controls;
- non-host controls absent;
- display-name edit lobby-only;
- reconnect state;
- initialized locked state;
- in-memory ticket only;
- snapshot reconciliation;
- stale event ignored;
- no room secret persistence.

### 7.7 Security and Redaction Tests

- no raw reconnect credential in logs or responses except the authorized issuance/reconnect response;
- no raw ticket or ticket hash in logs/broadcast/snapshot;
- reverse-proxy/middleware logging configuration cannot expose query/header secrets;
- error responses redact stack traces and credentials;
- wrong credential cannot leave/host/initialize/alter another player.

### 7.8 Migration Tests

Add migration coverage:

- upgrade `0003 -> 0004`;
- expected tables/indexes/checks/triggers;
- downgrade `0004 -> 0003`;
- no Feature 3 table loss or behavior change.

### 7.9 Verification Gate

Before Feature 4 completion:

- all backend unit/integration tests;
- `uv run pytest tests/unit -v`;
- `uv run pytest tests/integration -v`;
- `uv run ruff check .`;
- `npm test -- --run`;
- `npm run build`;
- migration upgrade/downgrade;
- no auction behavior added.

---

## 8. Implementation Phases

### Phase 0: Decision and Contract Freeze

**Objective:** Resolve plan-blocking transport details without changing approved gameplay/lobby decisions.

**Tasks:**

- confirm unresolved close-code mapping;
- confirm exact REST route casing/names;
- confirm HTTP credential/ticket header convention;
- confirm browser-safe WebSocket ticket handshake;
- confirm migration revision naming.

**Completion criteria:**

- no implementation proceeds with an unresolved credential transport ambiguity;
- all backend/frontend contract names are fixed.

**No file changes in this planning phase.**

### Phase 1: Database Foundation

**Objective:** Add transaction-safe room tables and constraints.

**Files:**

- `backend/alembic/versions/0004_feature_4_room_management.py`
- `backend/app/models/room.py`
- `backend/app/models/__init__.py`

**Tasks:**

- create tables;
- add constraints/indexes/triggers;
- implement no-host and host relationship;
- implement initialized timestamp invariants;
- implement active-slot/max-eight enforcement.

**Tests:**

- migration upgrade/downgrade;
- table/constraint checks;
- timestamp invariant tests.

**Completion criteria:**

- database rejects invalid state transitions and over-allocation;
- downgrade restores previous migration head.

### Phase 2: Room Models and Pure Domain Logic

**Objective:** Implement isolated room domain rules.

**Files:**

- `backend/app/schemas/room.py`
- `backend/app/services/room.py`

**Tasks:**

- Pydantic models;
- code generation;
- slot/join-order allocation;
- host election;
- active roster logic;
- state-transition validation;
- credential/ticket hash helpers.

**Tests:**

- unit tests;
- no live database.

**Completion criteria:**

- pure logic enforces the approved room invariants.

### Phase 3: Transactional Room Service

**Objective:** Put all room mutations behind explicit PostgreSQL transactions.

**Files:**

- `backend/app/services/room.py`
- `backend/app/services/room_reconciliation.py`
- `backend/app/models/room.py`

**Tasks:**

- create/join/leave;
- AI add/remove;
- display-name mutation;
- host transfer;
- reconnect/grace;
- room initialization;
- snapshot assembly;
- revision increment;

**Tests:**

- integration tests;
- concurrent joins/leaves/init/reconnect;
- critical lock-wait test.

**Completion criteria:**

- independent sessions serialize correctly;
- no mutation leaks partial state;
- expired reconnect uses post-lock `clock_timestamp()`.

### Phase 4: REST API

**Objective:** Expose transport-authoritative room operations.

**Files:**

- `backend/app/api/room.py`
- `backend/app/main.py`
- `backend/app/schemas/room.py`

**Tasks:**

- implement routes;
- stable errors;
- authorization;
- ticket issuance;
- snapshot GET;
- no secret leakage.

**Tests:**

- HTTP integration tests;
- Pydantic validation;
- host authorization;
- credential redaction.

**Completion criteria:**

- all REST operations delegate to room service;
- clients receive stable snapshots/errors.

### Phase 5: Presence and Ticket Security

**Objective:** Complete PostgreSQL-backed presence/ticket lifecycle.

**Files:**

- `backend/app/services/room.py`
- `backend/app/services/room_reconciliation.py`
- `backend/app/models/room.py`

**Tasks:**

- ticket issue/consume;
- atomic wrong-room/player/expiry/used rejection;
- presence sessions;
- final-socket grace transition;
- stale-session lease expiry;
- reconnection;
- backend-instance failure and stale-session reconciliation;
- reconciler/listener startup.

**Tests:**

- ticket cross-instance concurrency;
- presence sessions;
- stale-session/backend-crash simulation;
- heartbeat and stale-pong rejection;
- grace expiry;
- credential invalidation;
- log redaction.

**Completion criteria:**

- exactly one ticket consumer;
- no process affinity;
- reconnect cannot race slot reuse.

### Phase 6: WebSocket and NOTIFY

**Objective:** Deliver real-time room state across backend instances.

**Files:**

- `backend/app/api/room.py`
- `backend/app/main.py`
- `backend/app/services/room_notifications.py`

**Tasks:**

- WebSocket connection;
- ticket authentication;
- presence updates;
- in-transaction `pg_notify()` with post-commit delivery;
- local socket forwarding;
- revision filtering;
- snapshot repair.

**Tests:**

- WebSocket integration;
- multi-instance ticket use;
- missed/duplicate/out-of-order events;
- close/reconnect.

**Completion criteria:**

- PostgreSQL remains authoritative;
- delivery loss is recoverable from snapshot.

### Phase 7: Frontend Lobby

**Objective:** Integrate lobby UI using existing design-system primitives.

**Files:**

- `frontend/src/types/room.ts`
- `frontend/src/api/roomClient.ts`
- `frontend/src/hooks/useRoom.ts`
- `frontend/src/hooks/useRoomSocket.ts`
- `frontend/src/components/room/*`
- `frontend/src/App.tsx`

**Tasks:**

- create/join/lobby;
- roster/presence/host/AI controls;
- display-name editing;
- ticket memory handling;
- snapshot reconciliation;
- initialization UI.

**Tests:**

- Vitest/Testing Library component tests;
- no secret persistence;
- snapshot and event behavior.

**Completion criteria:**

- lobby is server-authoritative;
- no auction UI or behavior introduced.

### Phase 8: Hardening and Verification

**Objective:** Complete final correctness/security verification.

**Tasks:**

- run full suites;
- concurrency stress tests;
- migration upgrade/downgrade;
- log redaction review;
- snapshot/event consistency review;
- traceability review.

**Completion criteria:**

- verification gate passes;
- all ACs covered;
- no file or dependency outside approved scope.

---

## 9. Risks and Technical Decisions

### 9.1 Architectural Risks

| Risk | Mitigation |
|---|---|
| In-memory room state diverges across instances | All state mutations and snapshots derive from PostgreSQL |
| Room row lock held too long | Keep mutation transactions short and perform event forwarding after commit |
| NOTIFY loss | Snapshot reconciliation and revision filtering |
| Duplicate event publication | Increment revision once and enqueue `pg_notify()` within the same transaction |
| Stale transaction timestamp | Use `clock_timestamp()` after room lock |
| Circular host FK | Use deferrable constraint and explicit transaction ordering |
| Stale presence sessions after instance failure | PostgreSQL session leases; ping/pong refresh; reconciler expiration |

### 9.2 Concurrency Pitfalls

- Lock room before reading player/slot state.
- Do not decrement active counts outside a transaction.
- Do not allow a reconnect to race grace expiry or slot reuse.
- Do not use application-only max-eight checks.
- Do not permit two host rows.
- Do not decrement revision; execute `pg_notify()` only inside the mutating transaction and rely on post-commit delivery.

### 9.3 Security Concerns

- Never return credential hashes or raw credentials in snapshots/broadcasts.
- Never place reconnect credentials or tickets in WebSocket URLs.
- Redact credentials/tickets/hashes in all logs.
- Keep frontend tickets memory-only.
- Validate host and player authorization server-side.
- Rate-limit join/reconnect/ticket exchange.

### 9.4 Migration Risks

- Circular host FK must be deferrable.
- Downgrade must remove triggers/functions before tables.
- Partial indexes must match active presence semantics.
- Timestamp checks must allow initialized-to-closed rooms.
- Existing Feature 3 tables must remain untouched.

### 9.5 WebSocket Lifecycle Risks

- Ticket expiration and consumption must remain database-backed.
- Browser-safe handshake exact mechanism is unresolved.
- Final socket close must account for multiple simultaneous sockets.
- A crash without socket-close handling must be recovered by lease expiration.
- Stale or delayed heartbeat/pong must not revive expired sessions.
- HTTP heartbeat must not establish presence.
- Session leases must be extended only by authenticated WebSocket heartbeat/pong under the room lock.
- Reconnect cannot overwrite newer socket state.

### 9.6 Technical Decisions Requiring Approval

The approved specification leaves these unresolved:

1. exact WebSocket close codes/reasons;
2. exact REST route names and JSON field casing;
3. exact HTTP credential/ticket header scheme;
4. exact browser-safe WebSocket ticket handshake representation;
5. periodic reconciliation interval and rate.

The implementation must not silently choose behavior that conflicts with security or identity requirements.

### 9.7 Specification Ambiguity Check

No gameplay or room-state contradiction was found in the approved requirements.

The spec header currently says "Draft Requirements - Pending Review" even though the request presents the specification as approved. Treat the specification requirements as approved, and do not modify the spec solely for plan creation.

The exact route names and handshake representation remain intentionally unresolved and must be frozen before implementation.

---

## 10. Final Traceability

### 10.1 Functional Requirement Mapping

| Requirement | Implementation | Tests | Acceptance |
|---|---|---|---|
| FR-RC-1 to FR-RC-3 | room service, code generator, create REST | room unit/integration/migration | AC-1, AC-16 |
| FR-J-1 to FR-J-7 | join service, room lock, slot allocation | join/concurrency integration | AC-2, AC-10, AC-13 |
| FR-L-1 to FR-L-8 | leave service, lobby closure, initialized departure | leave/concurrency integration | AC-6, AC-13, AC-21 |
| FR-PI-1 to FR-PI-11 | room_players, credential/hash, display-name | identity/schema constraints | AC-8, AC-17, AC-19 |
| FR-LS-1 to FR-LS-12 | snapshots, leased presence sessions, ping/pong refresh, socket close and lease reconciliation | backend-failure/presence/socket integration | AC-12, AC-19 |
| FR-H-1 to FR-H-13 | host is-host fields, election/transfer service | host unit/integration | AC-5, AC-6, AC-7, AC-20 |
| FR-DR-1 to FR-DR-16 | grace fields, room locking, `clock_timestamp()` reconnect | reconnect lock-wait/concurrency | AC-7, AC-8, AC-8A, AC-8B |
| FR-IN-1 to FR-IN-10 | initialized transaction and immutability trigger | initialization integration | AC-3, AC-9, AC-19, AC-21 |
| FR-S-1 to FR-S-17 | authorization, redaction, ticket consume | security/redaction/ticket tests | AC-11, AC-11A, AC-11B, AC-18 |

### 10.2 Database Requirement Mapping

| Database Requirement | Migration/Model Element | Tests |
|---|---|---|
| Unique room code | rooms code unique/check | code uniqueness/collision |
| 1–8 slots | slot check + maintained `rooms.active_player_count` AFTER trigger with parent-room serialization; counter column privileges, TRUNCATE privileges, and no COUNT(*) invariant reject direct independent manipulation | genuine concurrent direct SQL insert/update/delete tests plus direct counter/TRUNCATE tests |
| unique active slot | partial unique `(room_id, slot)` | concurrent join/slot reuse |
| no initialized insert/delete | initialized immutable trigger/check | direct insert/delete rejection |
| no AI after initialization | trigger/check/room status invariant | AI add/remove tests |
| no-host state | deferrable composite host FK + nullable host + no-host invariant | host election/no-host tests |
| same-room host | unique `(room_id, id)` plus composite FK `(rooms.id, rooms.host_player_id) -> (room_players.room_id, room_players.id)` | room/host foreign-key tests |
| one host | partial unique is-host index plus transaction consistency | host transfer/reconnect tests |
| timestamp state | room status/timestamp checks | lobby/initialized/closed timestamp tests |
| credential secrecy/validity | hash-only reconnect field plus presence/kind constraints | credential invalidation/redaction tests |
| presence-session leases | lease timestamps plus stale-session reconciliation under the room lock | backend-failure, heartbeat, reconnect-race, and multiple-session tests |
| maximum 8 direct writes | maintained `rooms.active_player_count` updated by an AFTER trigger while the parent room row is locked; stale isolation cannot commit a ninth player | genuine two-session direct SQL insert/delete/active-to-left tests plus direct counter/TRUNCATE tests |
| ticket same-room integrity | composite FK `room_ws_tickets(room_id, player_id) -> room_players(room_id, id)` | mismatched room/player insert tests |
| ticket single use | conditional atomic update/used_at | cross-instance concurrent consumption |

### 10.3 WebSocket/API Requirement Mapping

| Requirement | Implementation | Tests |
|---|---|---|
| REST room operations | room API router/service | HTTP integration |
| authoritative snapshot | snapshot service; revision | snapshot/WebSocket tests |
| room/player ticket binding | composite FK and conditional consume with hash, room, player, and session | wrong room/player/session tests |
| no ticket in URL/log | handshake contract and redaction | security/log/URL tests |
| PostgreSQL NOTIFY | in-transaction `pg_notify()` plus notifier/listener | commit/rollback/missed-event tests |
| multi-instance delivery | PostgreSQL only | cross-instance ticket tests |
| no external broker | no dependencies | architecture verification |

### 10.4 Acceptance Criterion Mapping

| AC | Primary Verification |
|---|---|
| AC-1 | room creation and slot/host integration tests |
| AC-2 | active count/slot concurrency tests, including genuine concurrent direct SQL over-allocation |
| AC-3 | initialization validation tests |
| AC-4 | AI lobby/initialized tests |
| AC-5 | host authorization tests |
| AC-6 | voluntary host departure tests |
| AC-7 | host grace expiry/reconnect tests |
| AC-8 | reconnect identity/slot tests |
| AC-8A | grace expiry/slot reuse tests |
| AC-8B | controlled lock-wait integration test |
| AC-9 | initialized immutability tests |
| AC-10 | independent-session concurrency tests |
| AC-11 | snapshot/response redaction tests |
| AC-11A | ticket consumption concurrency tests, including wrong logical session |
| AC-11B | log/storage/broadcast redaction tests |
| AC-12 | missed-event snapshot tests |
| AC-13 | state-transition/error tests |
| AC-14 | Feature 1–3 regression suites |
| AC-15 | complete verification gate |
| AC-16 | code alphabet/uniqueness tests |
| AC-17 | display-name/AI fill tests |
| AC-18 | credential/ticket transport/security tests |
| AC-19 | connected versus reconnecting initialization tests |
| AC-20 | no-host/host restoration tests |
| AC-21 | initialized departure/auction-boundary tests |
