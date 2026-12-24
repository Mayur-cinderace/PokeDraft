# Feature 4 - Room and Player Management: Specification

**Status:** Draft Requirements - Pending Review
**Depends On:** Feature 1 (Foundation), Feature 2 (Pokemon Data Foundation), Feature 3 (Pokemon Valuation Engine)
**Implementation Gate:** No application code, migrations, dependencies, or implementation plan may begin until this specification is reviewed and approved.

---

## 1. Scope and Exclusions

### 1.1 Included

- Creation and lookup of multiplayer rooms.
- Globally unique, human-usable room codes.
- Joining, voluntary departure, and presence tracking.
- Stable human and AI player identities.
- Slot allocation for up to 8 total players.
- Lobby state snapshots and real-time room events.
- Host permissions and host transfer.
- Human disconnection, reconnect grace, and reconnection identity reclaim.
- Atomic room initialization and immutable roster locking.
- Room lifecycle and valid state transitions.
- PostgreSQL persistence and concurrency constraints.
- REST and WebSocket contracts for room/lobby communication.
- Security, error, and test requirements.

### 1.2 Excluded

- Auction timers and countdown behavior.
- Bid submission or bid ordering.
- Pokemon auction execution.
- Credits or budget settlement.
- AI bidding or strategy.
- Manual valuation overrides.
- Account registration or a general authentication system.
- End-user matchmaking or public room discovery.
- Email, social login, chat, spectator mode, or replay/history beyond room presence.
- Closed-room physical deletion and retention policy; closure records remain until a separate retention policy is approved.

Room management ends when the room roster is atomically locked. The `initialized` state is a handoff point for the future auction feature, not auction execution.

---

## 2. Existing Decisions to Preserve

The implementation must preserve all of the following:

- A room supports at maximum 8 player slots.
- A room must contain at least 1 connected human player to initialize.
- Multiplayer is networked and uses the existing FastAPI/PostgreSQL architecture.
- The player who creates a room becomes its host.
- Players create rooms and join existing rooms by a unique room code.
- AI players may fill available player slots while the lobby is open.
- AI players cannot replace disconnected or departed players after room initialization.
- A host disconnection preserves host identity during a reconnect grace period.
- Voluntary host departure or grace-period expiry transfers hosting to the oldest connected human.
- Reconnecting players reclaim their original player identity and slot.
- The player roster becomes locked when the room is initialized.
- The backend is authoritative for all room state and permissions.

---

## 3. Terminology

- **Room:** A persistent lobby and future auction container.
- **Player:** A stable slot entry representing either a human or AI.
- **Human:** A network participant holding a server-issued reconnect credential.
- **AI:** A server-controlled participant without a reconnect credential.
- **Host:** The human player currently granted lobby-management permissions.
- **Slot:** A stable roster position from 1 through 8.
- **Join order:** A monotonically increasing server-assigned position used for identity and oldest-human host fallback.
- **Lobby:** The mutable pre-auction state in which players and AI participants may be added or removed.
- **Initialized:** The terminal roster-locking state before auction execution.
- **Reconnection grace:** The configured interval during which a disconnected human may reclaim its player identity.
- **Room revision:** A monotonically increasing server-maintained integer used to order lobby snapshots and events.
- **Host state:** `host_player_id` is either the server-selected human player ID or `NULL` for a temporary no-host state.
- **Temporary no-host state:** A valid transient room state in which no connected human is eligible to hold hosting, so `host_player_id = NULL` and no player has `is_host = true`.
- **Active roster member:** A non-departed human or AI player. In `lobby`, a human must have `presence = connected` or `reconnecting` to remain active. Reconnecting humans remain active but are not connected. In `initialized`, all non-departed human and AI rows locked at initialization remain active roster members, including reconnecting humans.
- **Departed member:** A human with `presence = left`, or an AI removed from the lobby. Departed members are not active roster members and AI members cannot be represented as departures after initialization.

---

## 4. Room States and Transitions

The authoritative room status is one of:

- `lobby`
- `initialized`
- `closed`

| From | Action | To |
|---|---|---|
| No room | Creator creates a room | `lobby` |
| `lobby` | Host initializes the roster | `initialized` |
| `lobby` | The last human leaves voluntarily | `closed` |
| `lobby` | The last human's reconnect grace expires | `closed` |
| `initialized` | Host or human departs | `initialized` |
| `initialized` | Future auction-owned close decision | `closed` |
| `closed` | None | None |

Additional rules:

- No room may be reopened after initialization or closure.
- A room cannot initialize unless it contains 1–8 players and at least 1 connected human.
- Reconnecting humans remain in the roster but are not counted as connected and cannot satisfy the initialization requirement.
- Initialization locks all active roster members: every non-departed human, including reconnecting humans, and every AI player present in the lobby. It does not add or replace roster members.
- A temporary no-host state is valid in `lobby` and `initialized`; it is never a separate room status.
- In `initialized`, a human departure, including host departure, does not create or execute auction termination behavior and does not close the room by itself. It only changes room membership and host state.
- Initialization is one PostgreSQL transaction. Player slot allocation, status change, and `room_revision` increment commit atomically.
- The future auction feature must create or consume auction state only after observing `initialized`.
- `initialized` is not an auction state and must not contain timers, bids, credit balances, or AI strategy behavior.

---

## 5. Room Creation and Unique Codes

- Only the backend creates room records.
- Every room has a server-generated UUID.
- Every room has a case-insensitive unique room code.
- Room codes contain exactly 6 uppercase characters.
- The room-code alphabet is explicitly `ABCDEFGHJKLMNPQRSTUVWXYZ23456789`.
- The alphabet excludes `I`, `O`, `0`, and `1`.
- The join API must normalize a submitted code to uppercase and reject malformed codes.
- PostgreSQL enforces uniqueness of room codes.
- Code collisions must be retried inside the create transaction or service.
- A room code is a discovery identifier, not an authorization secret.
- The system is not required to support user-defined room names or public room search.
- Closed rooms should not accept joins.

### 5.1 Creation Requirements

FR-RC-1: The creator must receive a successful response containing:

- room ID and room code;
- the creator's player ID and slot;
- whether the creator is host;
- a human reconnect credential;
- the initial room snapshot and `room_revision`.

FR-RC-2: The creator is server-allocated to slot 1 and becomes the initial host.

FR-RC-3: Creation must fail without a partial room if room code generation or player creation cannot commit.

---

## 6. Joining and Leaving

### 6.1 Join

FR-J-1: A join attempt identifies the room by code only.

FR-J-2: A joining human receives a new player identity. The client must never supply or select a player ID.

FR-J-3: The join service chooses the lowest available slot from 1–8 under a transaction and room-row lock.

FR-J-4: A join fails with `ROOM_FULL` when no slot is available.

FR-J-5: A join fails with `ROOM_NOT_LOBBY` for initialized or closed rooms.

FR-J-6: A join requires no duplicate join credential. Reusing a reconnect credential is a reconnect operation, not a join.

FR-J-7: The join operation increments `room_revision` and publishes a server snapshot/event.

### 6.2 Voluntary Leave

FR-L-1: A human leaves by presenting its server-issued credential over an authenticated request or WebSocket session.

FR-L-2: The backend determines the leaving player. The client-provided `player_id` is advisory only and must not authorize departure.

FR-L-3: In `lobby`, a departing human becomes inactive and frees its slot. It is removed from the active roster, and the slot may be reused for a join or AI allocation. Slot numbers are not reassigned for other existing players.

FR-L-4: In `initialized`, a human departure is recorded in the locked roster as `left`; the same player ID must not be reassigned.

FR-L-5: AI removal is permitted only by the host and only while in `lobby`.

FR-L-6: If a host leaves voluntarily in `lobby` or `initialized`, host transfer occurs atomically with departure. The departed host becomes `left`, its reconnect credential becomes invalid, and it cannot reclaim membership or host position. The new host is the oldest connected human remaining in the room.

FR-L-7: If the last human leaves voluntarily while the room is `lobby`, the room becomes `closed` even if AI players remain. AI players remain historical roster rows but are not active and no lobby operations are allowed.

FR-L-8: If the last human leaves an `initialized` room, Feature 4 records the room as `initialized` with no connected human and may enter a temporary no-host state. Feature 4 does not close the room or decide whether a future auction continues, pauses, or terminates.

---

## 7. Player Identity and Slot Allocation

FR-PI-1: Every player has a server-generated UUID and a stable slot between 1 and 8.

FR-PI-2: Slots belong to the active player while that player is in the lobby. Roster locking preserves slots for initialized rooms.

FR-PI-3: `join_order` is server-assigned and never derived from the client or slot number.

FR-PI-4: A human's reconnect credential is unique, cryptographically random, and never stored in plaintext.

FR-PI-5: A reconnect credential may only reclaim the exact player/room pair that issued it.

FR-PI-5A: A reconnect credential remains valid until voluntary departure, grace expiry, or room closure.

FR-PI-5B: At grace expiry, the credential is atomically invalidated with the transition of `presence` to `left`. The player ID and original lobby slot are never reclaimed by that expired player.

FR-PI-5C: If a lobby slot is reused after grace expiry, reconnect validation must reject the expired credential and must not bind the credential to the replacement human or AI. The expired player cannot reclaim its former identity or slot.

FR-PI-6: A player ID and reconnect credential do not grant host rights outside their room.

FR-PI-7: AI players receive server-generated player IDs, deterministic display names, and no reconnect credentials.

FR-PI-8: Human display names are optional. After trimming, a display name is at most 20 characters. The server generates `Player-` plus a short server-generated identifier when a client omits or submits an invalid display name.

FR-PI-9: The maximum player count is enforced by a PostgreSQL constraint or trigger in addition to application transaction locking.

FR-PI-10: A human display name may be changed only while the room status is `lobby`.

FR-PI-11: An initialized or closed room rejects display-name changes for every player.

---

## 8. Human and AI Representation

The roster must expose a stable representation:

- `player_id`
- `kind`: `human` or `ai`
- `display_name`
- `slot`
- `join_order`
- `presence`: `connected`, `reconnecting`, or `left`
- `is_host`

AI requirements:

- AI participants are server-created only.
- Room creation automatically fills slots 2–8 with AI participants in the same transaction as the creator.
- When a human joins a full lobby, the lowest-slot AI is removed and the human receives that slot in the same transaction.
- The host may add an AI to the lowest available slot while `lobby`; manually removed AI seats are not automatically refilled.
- AI players are never added automatically during initialization or by reconciliation.
- The host may remove an AI only while `lobby`.
- AI count plus human count must not exceed 8.
- AI participants remain `connected` for lobby purposes.
- An AI cannot become host.
- An AI cannot contain or reveal a reconnect credential.
- AI identity and roster membership remain stable after initialization.
- No AI replacement is permitted after initialization.

---

## 9. Lobby State and Player Presence

FR-LS-1: The backend may return a complete lobby snapshot at any time.

FR-LS-2: A snapshot includes room code, status, host player ID, revision, all roster players, active player count, human count, AI count, and `initialized_at` when applicable.

FR-LS-3: A human is `connected` only while it has an active, authorized WebSocket session. HTTP activity or heartbeat alone never establishes or maintains connected presence.

FR-LS-4: An unexpected socket close initiates or refreshes the reconnecting state for the identified human.

FR-LS-5: Multiple simultaneous sessions for one human are permitted as long as all are authorized; presence remains `connected` until no active session remains.

FR-LS-6: A human returns to `connected` atomically on successful credential validation and socket establishment.

FR-LS-7: Repeated disconnect or reconnect operations must be idempotent.

FR-LS-8: AI presence is always `connected` except after voluntary removal or room closure.

FR-LS-9: A stale or superseded socket must not overwrite newer presence or room state.

FR-LS-10: A snapshot must include an immutable `room_revision` and is the source of truth for UI rendering.

FR-LS-11: Reconnecting humans are represented with `presence = "reconnecting"` and must not be reported as connected.

FR-LS-12: Reconnecting humans remain rostered and retain their slot. In `initialized`, they remain in the locked roster; in `lobby`, their slot remains reserved for the grace period.

---

## 10. Host Permissions and Transfer

FR-H-1: Host status is derived from server state and never accepted from a mutating API payload or WebSocket intent.

FR-H-2: Host-only lobby operations include:

- adding or removing AI players;
- initializing the room.

FR-H-3: The creator is host at creation.

FR-H-4: A host-only operation succeeds only when the credential maps to the room's current host.

FR-H-5: Host identity remains the same player ID during the host reconnect grace period. The room does not enter no-host solely because the host is reconnecting.

FR-H-6: A voluntary host departure or host grace-period expiry transfers hosting immediately to the oldest connected human by `join_order`.

FR-H-7: If no connected human is eligible for transfer, the room enters the temporary no-host state:

  - `host_player_id = NULL`;
  - no player has `is_host = true`;
  - the room remains `lobby` or `initialized` according to its existing room status.

FR-H-8: Host restoration is permitted only when a disconnected host reconnects before the grace deadline and is still recorded as host. It becomes `connected` and remains host; no new host transfer occurs.

FR-H-9: When a no-host state is resolved by a reconnecting human, the server assigns host to the oldest connected eligible human by `join_order`. The reconnecting human does not receive priority solely by reconnecting.

FR-H-10: A previous host whose grace has expired is marked `left`, is no longer part of the active roster, and can never reclaim membership or hosting through reconnection.

FR-H-11: A voluntarily departed host is marked `left`, cannot reconnect, and can never reclaim membership or hosting.

FR-H-12: A successfully reconnecting non-host never displaces the current host outside a no-host state. When a no-host state resolves, exactly one human becomes host.

FR-H-13: A host transfer or host restoration increments `room_revision` and publishes a host-change event.

---

## 11. Disconnection and Reconnection

FR-DR-1: A network/socket disconnection must not remove the human player's roster identity or slot.

FR-DR-2: The disconnected player enters `reconnecting` with a server-set grace deadline.

FR-DR-3: The reconnect grace period defaults to 60 seconds and is configurable through server-side settings. The deadline is stored and evaluated in PostgreSQL timestamps.

FR-DR-4: A reconnect request must present the original room code and human reconnect credential.

FR-DR-5: A successful reconnect must return the original `player_id`, `slot`, `join_order`, host status, and current snapshot.

FR-DR-6: A reconnect cannot join a closed room or create a replacement identity.

FR-DR-7: Reconnect to an initialized room is allowed only for a player still in the locked roster and not marked `left`.

FR-DR-8: Grace expiry marks the player `left` and starts host transfer if applicable.

FR-DR-8A: If a lobby's last human grace expires, the room is closed even if AI players remain.

FR-DR-8B: If grace expiry occurs with no connected human eligible for host transfer, the room enters a temporary no-host state.

FR-DR-8C: The expired host cannot restore or reclaim hosting. A reconnect after grace expiry fails as `RECONNECT_EXPIRED`.

FR-DR-9: A reconnect after grace expiry must fail with `RECONNECT_EXPIRED`.

FR-DR-10: The implementation must not use in-memory-only timers for authoritative grace expiry. PostgreSQL deadlines are authoritative. Grace reconciliation uses both on-request reconciliation and a lightweight periodic process.

FR-DR-11: Reconciliation may happen on room access or a lightweight periodic application process. It must not depend on a single backend instance.

FR-DR-12: In `lobby`, expiry frees the original slot for subsequent join or AI allocation. In `initialized`, the slot remains reserved in the locked roster.

FR-DR-13: Grace expiry, credential invalidation, slot reuse, reconnect validation, and join or AI allocation must be serialized by the same PostgreSQL room transaction/row lock.

FR-DR-14: A reconnect request that arrives concurrently with grace expiry or slot reuse must observe the committed `presence = left` state and fail as `RECONNECT_EXPIRED`; it must not create a replacement player or alter the reused slot.

FR-DR-15: Every reconnect transaction must first acquire the room-scoped transaction lock and only then evaluate the reconnect grace deadline. The backend must compare `reconnect_grace_expires_at` with PostgreSQL `clock_timestamp()` (or an equivalent database wall-clock timestamp evaluated after lock acquisition), not with `CURRENT_TIMESTAMP` or `now()`.

FR-DR-15A: PostgreSQL `CURRENT_TIMESTAMP` and `now()` represent the transaction start time and may be stale while a transaction waits for the room lock. They must not be used for reconnect grace-deadline enforcement.

FR-DR-16: If a reconnect transaction observes that the deadline has passed, it must atomically mark the player `left`, invalidate the reconnect credential, perform the required host transfer or lobby-room closure, and reject the reconnect. The deadline comparison and all resulting state transitions remain in the same transaction. It must not wait for or rely on the periodic reconciler.

---

## 12. Initialization and Roster Locking

FR-IN-1: Only the current host may initialize.

FR-IN-2: Initialization fails if the room is not `lobby`.

FR-IN-3: Initialization fails if the room contains fewer than 1 or more than 8 active players.

FR-IN-4: Initialization fails if there is no connected human player.

FR-IN-4A: Humans with `presence = "reconnecting"` are still roster members but are never counted as connected for initialization.

FR-IN-5: Repeated initialization requests are idempotent when the roster state and revision already match.

FR-IN-6: Initialization executes atomically:

1. lock the room row;
2. validate host and roster;
3. set status to `initialized`;
4. set `initialized_at`;
5. preserve all player IDs and slots;
6. increment `room_revision`;
7. commit.

FR-IN-6A: Initialization does not add AI players or otherwise alter the existing roster.

FR-IN-7: No player may be inserted or deleted from an initialized roster.

FR-IN-8: No AI may be added or removed after initialization.

FR-IN-9: No slot may be reassigned after initialization.

FR-IN-10: The active valuation version is not frozen or mutated by room initialization. Auction code will depend on Feature 3's active valuation snapshot separately.

---

## 13. Database Persistence and Constraints

### 13.1 Proposed Tables

The implementation may use names that match repository conventions, but the following relationships are required:

**rooms**

- `id` UUID primary key.
- `code` varchar unique.
- `status` constrained to `lobby`, `initialized`, `closed`.
- `host_player_id` nullable UUID, corrected transactionally and referenced by a deferrable constraint.
- `room_revision` integer/long integer, not negative.
- `created_at` is always non-null.
- `initialized_at` is non-null after initialization and remains non-null if the room later closes.
- `closed_at` is non-null if and only if `status = closed`.
- reconnect grace configuration or a grace deadline is stored per disconnect where needed.

**room_players**

- `id` UUID primary key.
- `room_id` UUID foreign key.
- `kind` constrained to `human`/`ai`.
- `display_name` varchar.
- `slot` integer constrained from 1–8.
- `join_order` bigint.
- `presence` constrained to `connected`/`reconnecting`/`left`.
- `is_host` boolean.
- `display_name_changed_at` nullable timestamp, supporting lobby-only display-name mutation validation.
- `reconnect_token_hash` nullable for humans and always null for AI.
- `reconnect_grace_expires_at` nullable and `last_seen_at`.
- `roster_locked_at` nullable.
- `left_at` nullable.

**room_ws_tickets**

- server-generated opaque ticket ID or hash;
- `room_id` and `player_id` foreign keys;
- `used_at` nullable timestamp;
- `expires_at` timestamp;
- ticket purpose limited to WebSocket authentication.
- Ticket TTL is 30 seconds by default and configurable server-side.
- Ticket identity is stored hashed. The raw ticket is issued once and is not retained by the database.

**room_presence_sessions** (only if needed for multiple socket sessions)

- server-generated session ID;
- room/player foreign keys;
- connected or closed state;
- connected_at and disconnected_at.

### 13.2 Constraints

- Unique room code.
- Unique active player slot by room.
- Unique `join_order` by room.
- Maximum 8 active player rows enforced by transaction plus PostgreSQL trigger or equivalent hard database enforcement.
- Host is a player in the same room.
- AI must not have a reconnect token.
- Human must have a reconnect token in an appropriate lifecycle where credentials are issued.
- Roster mutations cannot add or remove a player once `rooms.status = initialized`.
- Display-name mutations require `rooms.status = lobby`.
- Presence/host updates are allowed after initialization.
- Partial unique index permits only one host-like player per room, or equivalent validated host constraint.
- `host_player_id = NULL` is allowed only with no row having `is_host = true`; the database constraint or transaction invariant must support this temporary no-host state.
- A non-null `host_player_id` must identify a human in the same room with `presence = connected` or `reconnecting` within grace; a host in `reconnecting` is retained during grace.
- A player with `presence = left` cannot remain `is_host = true` or `host_player_id`.
- In `initialized`, player insert/delete is forbidden and departure only changes presence.
- Room revision increments atomically and never decreases.
- `initialized_at` is non-null if and only if the room has entered `initialized`; it remains non-null after a transition to `closed`.
- `closed_at` is set if and only if status is `closed`.

### 13.3 Concurrency

- Mutating room operations execute in explicit transactions.
- The `rooms` row is locked with `SELECT ... FOR UPDATE` before membership or host changes.
- Join, leave, AI add/remove, host transfer, presence expiry, reconnect, ticket consumption, and initialization serialize on the room row or another PostgreSQL transactionally enforced room-scoped lock.
- Ticket consumption must atomically validate the room ID, player ID, expiry, and unused state, then set `used_at` in the same transaction. A concurrent instance cannot consume the same ticket successfully twice.
- PostgreSQL, not an in-memory dictionary or lock, is authoritative.
- Multiple backend instances may perform mutations concurrently.
- Room mutations must publish WebSocket events only after commit.
- Each mutation must increment revision exactly once.
- Idempotent operations must not increment revision twice.

---

## 14. API Contracts

REST mutations use JSON and Pydantic request/response models. Proposed routes:

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/rooms` | Create a room |
| `GET` | `/api/rooms/{code}` | Read an authorized room snapshot |
| `POST` | `/api/rooms/{code}/join` | Join by room code |
| `POST` | `/api/rooms/{code}/reconnect` | Reclaim a human identity |
| `DELETE` | `/api/rooms/{code}/players/me` | Voluntary leave |
| `PATCH` | `/api/rooms/{code}/players/me/display-name` | Change human display name in lobby |
| `POST` | `/api/rooms/{code}/ws-ticket` | Exchange reconnect credential for a short-lived WebSocket ticket |
| `POST` | `/api/rooms/{code}/players/ai` | Add AI; host-only |
| `DELETE` | `/api/rooms/{code}/players/ai/{player_id}` | Remove AI; host-only |
| `POST` | `/api/rooms/{code}/initialize` | Lock the roster; host-only |
| `POST` | `/api/rooms/{code}/heartbeat` | Refresh presence if needed |

The exact route shape may be changed during implementation planning, but it must preserve these operations and identities.

### 14.1 Create Room

Request:

```json
{
  "display_name": "Optional"
}
```

`display_name` is optional and must be server-validated.

Response:

```json
{
  "room": {},
  "player": {},
  "reconnect_token": "opaque-one-time-credential"
}
```

The reconnect token is issued only at creation/join/reconnect where appropriate and must not appear in WebSocket broadcasts or room snapshots.

### 14.2 Join Room

Request:

```json
{
  "display_name": "Optional"
}
```

Response includes the original `player_id`, assigned slot, reconnection credential, host status, and full snapshot.

### 14.3 Reconnect

Request:

```json
{
  "reconnect_token": "opaque credential"
}
```

The room code and token are validated by the backend. The response never accepts or returns another player's identity.

### 14.3A WebSocket Ticket

The reconnect credential is exchanged over HTTPS for a short-lived, single-use WebSocket ticket:

```json
{
  "reconnect_token": "opaque credential"
}
```

Response:

```json
{
  "ticket": "opaque short-lived ticket",
  "expires_at": "server timestamp"
}
```

The ticket must be bound to a logical WebSocket connection attempt/session and to the room and player. It is not bound to a specific backend process or instance. Any backend instance may validate it. It is consumed when a valid WebSocket connection is established and cannot be reused. The ticket TTL is 30 seconds by default and configurable server-side. The long-lived reconnect credential and raw/hashed ticket values never appear in the WebSocket URL, logs, or broadcasts.

The ticket issuance and consumption paths must reject mismatch between the ticket's room/player binding and the requested room/player. Atomic PostgreSQL consumption prevents a second backend instance or concurrent request from accepting a consumed ticket.

### 14.3B Display Name

Request:

```json
{
  "display_name": "Optional"
}
```

An omitted or invalid display name is replaced with `Player-` plus a short server-generated identifier. Names are trimmed and limited to 20 characters. The mutation is rejected unless the room is `lobby`.

### 14.4 Leave

Request: authenticated credential only; no player ID required.

Response: current room snapshot or, if closed, a terminal snapshot with status `closed`.

### 14.5 Initialize

Request: authenticated credential only; no client-provided host or player ID fields.

Response: authoritative initialized snapshot.

### 14.6 Snapshot Shape

The snapshot response must use one stable shape and include:

- `room_id`
- `code`
- `status`
- `host_player_id`
- `room_revision`
- `created_at`
- `initialized_at`
- `closed_at`
- `players`
- `human_count`
- `ai_count`

AI removal and player departure must not expose reconnect credentials or hashed credentials.

### 14.7 HTTP Status and Error Mapping

- `400 INVALID_REQUEST`
- `404 ROOM_NOT_FOUND`
- `409 ROOM_FULL`
- `409 ROOM_NOT_LOBBY`
- `409 ROOM_ALREADY_INITIALIZED`
- `409 PLAYER_NOT_ACTIVE`
- `409 RECONNECT_EXPIRED`
- `401 WEBSOCKET_TICKET_INVALID`
- `401 WEBSOCKET_TICKET_EXPIRED`
- `409 WEBSOCKET_TICKET_CONSUMED`
- `403 WEBSOCKET_TICKET_ROOM_MISMATCH`
- `403 WEBSOCKET_TICKET_PLAYER_MISMATCH`
- `403 HOST_REQUIRED`
- `403 INVALID_RECONNECT_CREDENTIAL`
- `410 ROOM_CLOSED`
- `429 RATE_LIMITED`

Error responses must use a stable Pydantic error envelope and must not expose credentials, SQL text, or stack traces.

---

## 15. WebSocket Requirements

The lobby is exposed by FastAPI WebSockets using the existing backend process:

`/api/ws/rooms/{code}`

The WebSocket must not accept a reconnect credential or client-provided player ID in the URL or elsewhere. A ticket is exchanged over HTTPS and is supplied through the connection-time WebSocket handshake mechanism that does not place secrets in the URL. The ticket is not stored in browser history or local storage.

### 15.1 Connection

- The room code and ticket are validated against the server database.
- Invalid or reused tickets receive a WebSocket close code plus a stable application reason.
- Expired tickets, previously consumed tickets, tickets used with the wrong room, and tickets used with the wrong player are rejected.
- Ticket consumption is atomic in PostgreSQL. It must set `used_at` and establish the room/player-bound WebSocket session in one transaction or through an equivalent PostgreSQL-enforced atomic operation.
- A ticket is bound to a logical connection attempt/session, not to a backend process or instance. Any backend instance may validate it, but PostgreSQL atomic consumption ensures only one instance can consume it successfully.
- A successfully consumed ticket is permanently unusable, including after requests arrive on multiple backend instances.
- Ticket exchange requires the long-lived reconnect credential over HTTPS; the credential is never written to WebSocket URLs or logs.
- The exact ticket handshake representation is implementation-specific, but it must never place the ticket in the WebSocket URL or a URL-derived access-log field. The ticket must never be persisted in browser history, local storage, room snapshots, or broadcast events.
- A successful connection updates the player's presence to `connected`.
- Closed rooms reject new connections.
- Initialized rooms allow reconnection only for rostered, not-left humans.
- AI state requires no WebSocket client connection.

### 15.2 Server-to-Client Events

The server may send:

- `room.snapshot`
- `room.player_joined`
- `room.player_left`
- `room.presence_changed`
- `room.host_changed`
- `room.initialized`
- `room.closed`
- `room.error`

Each event must include at least:

- `room_id`
- `room_revision`
- `event_id`
- `event_type`
- `timestamp`
- `payload`

Each mutation is transactionally associated with exactly one revision. A snapshot is the self-healing fallback.

### 15.3 Client Intents

Client WebSocket intents must be limited to:

- `room.subscribe` (or connection itself performs subscription);
- `room.heartbeat`;
- `room.request_snapshot`.

Mutations belong in REST endpoints so authorization and input validation follow one path. The implementation must not accept `set_host`, `set_player`, `add_ai`, `remove_ai`, or `initialize` intents carrying client-authoritative identities.

### 15.4 Multi-Instance Delivery

- PostgreSQL is the authoritative mutation store.
- Mutations may publish a PostgreSQL `NOTIFY` payload after commit.
- An instance subscribes to room notification channels and forwards committed events to local WebSocket connections.
- The client resynchronizes from `GET /rooms/{code}` after a missed sequence, duplicate event, or disconnect.
- No external queue, Redis, or lock service is required.
- A snapshot endpoint remains correct even if WebSocket delivery is lost.

---

## 16. Security and Error Handling

FR-S-1: No mutating endpoint trusts a client-provided player ID or host flag for authorization.

FR-S-2: Human authorization derives from server-issued reconnect credentials or an active authenticated session bound to the room and player.

FR-S-3: Reconnect credentials are cryptographically random and stored only as cryptographic hashes.

FR-S-3A: Raw reconnect credentials, raw WebSocket tickets, reconnect credential hashes, and ticket hashes must never be written to logs or broadcasts.

FR-S-3B: Reverse-proxy access logs, application logs, monitoring traces, error reports, and WebSocket handshake logs must redact the reconnect credential, ticket, ticket hash, and any authorization header containing one.

FR-S-4: Reconnect credentials and WebSocket tickets must be transmitted only over TLS in deployed environments. Credentials and ticket hashes must not be logged or broadcast.

FR-S-5: Room codes are public discovery identifiers and cannot replace authentication.

FR-S-6: Joining a room does not expose another player's reconnect credential.

FR-S-7: Display names are length-limited, trimmed, and escaped by the frontend as text.

FR-S-8: Pydantic validates all room code, slot, name, UUID, and enum inputs.

FR-S-9: WebSocket origin and CORS policies follow the existing deployment settings.

FR-S-10: Room creation, join, reconnect, and auction bid operations are rate-limited per client IP at the HTTP/ASGI layer to reduce code guessing and abuse.

FR-S-11: Database and stack trace details must never be returned to clients.

FR-S-12: Abandoned, closed, or expired credentials must not authorize subsequent operations.

FR-S-13: Room lookup must not enumerate private/unreturned player credentials.

FR-S-14: PostgreSQL transactions must roll back fully on validation or mutation failure.

FR-S-15: WebSocket tickets are short-lived, single-use, room/player-bound credentials. Reuse and expired-ticket attempts must fail.

FR-S-16: Tickets must never be persisted in browser history, local storage, session storage, cookies, room snapshots, or broadcast events. The frontend may keep a ticket only in memory for the one connection attempt.

FR-S-17: WebSocket ticket binding is logical to the room, player, and connection attempt/session. It is not a backend-process affinity requirement. Ticket validation may occur on any backend instance.

---

## 17. Dependencies on Features 1-3

### Feature 1

- FastAPI app and router registration.
- Async SQLAlchemy session/provider.
- Alembic migration mechanism.
- PostgreSQL test database isolation.
- React/TypeScript/Vite shell and design-system primitives.

### Feature 2

- Active `dataset_versions` remain independent of room records.
- Room initialization must not mutate ingestion or eligibility data.
- Roster IDs are not Pokémon IDs or dataset IDs.

### Feature 3

- Room initialization may reference the active valuation version in future auction state but must not copy or alter it.
- The Feature 3 `BaseBidOverrideContract` remains a later integration contract and is not implemented here.
- AI/bidding behavior must not be coupled to room-management code.
- Feature 4 must preserve valuation snapshot immutability.

---

## 18. Frontend Requirements

- The lobby UI must render only backend-authoritative snapshots.
- The UI must not infer host status or player identity from user input.
- The UI must provide create-room and join-by-code flows.
- The lobby must display human/AI entries, presence, host, slot, and room code.
- Host-only controls must be disabled or hidden until the returned snapshot marks the player host.
- Optional human display names must use server-provided fallbacks and may only be edited during `lobby`.
- AI players must be added manually through host-only lobby controls; initialization must not auto-fill.
- The UI must never store a reconnect credential in room snapshot state, logs, or URLs.
- The UI must distinguish `connected`, `reconnecting`, `left`, and room `closed`.
- The UI must reconcile missed WebSocket events with an HTTP snapshot.
- WebSocket close/reconnect must trigger HTTPS credential-based reclaim and exchange for a short-lived ticket; the reconnect credential must not enter a WebSocket URL.
- Initialization must require confirmation and display a locked-roster success state.
- The UI must not expose AI replacement or roster editing after initialization.
- Existing catalog and valuation tabs must remain usable.

---

## 19. Unit and Integration Testing Requirements

### 19.1 Unit Tests

Unit tests must cover:

- room code normalization and generation character rules;
- room code collision retry logic with a mocked service;
- slot allocation selecting the lowest available slot;
- room status transition validation;
- host-only permission mapping;
- host transfer to the oldest connected human;
- temporary no-host state and subsequent host restoration/election;
- display-name fallback and lobby-only mutation;
- HTTP heartbeat does not establish connected presence;
- initialization with no connected human and with only reconnecting humans;
- 30-second configurable, single-use WebSocket ticket validation;
- reconnect grace deadline logic;
- reconnect transaction acquires the room lock before deadline evaluation;
- reconnect transaction uses PostgreSQL `clock_timestamp()` rather than transaction-start timestamps;
- reconnect transaction that starts before deadline but acquires lock after deadline fails;
- expired reconnect atomically invalidates credential and applies host transfer or lobby closure;
- reconnect identity reclaim;
- expired-grace credential invalidation and slot reuse;
- serialized reconnect-versus-slot-reuse behavior;
- atomic ticket consumption and concurrent cross-instance reuse rejection;
- wrong-room and wrong-player ticket rejection;
- ticket and credential redaction from log payloads;
- initialized roster mutation rejection;
- AI add/remove rules;
- HTTP and WebSocket Pydantic request validation;
- credential hashing and constant-time verification helpers;
- no player or host identity trust from mutation payloads.

Unit tests must be isolated and require no live PostgreSQL server.

### 19.2 PostgreSQL Integration Tests

Integration tests use only `pokedraft_test` and Alembic migrations.

Required coverage:

- migration upgrade/downgrade and constraint creation;
- unique room code enforcement;
- initialized-to-closed transition retains initialized_at and sets closed_at;
- lobby closure leaves initialized_at null and sets closed_at;
- room creation and creator host identity;
- join reaching 8 slots fails on the ninth player;
- concurrent joins allocate distinct slots without exceeding 8;
- add/remove AI in lobby;
- AI cannot be added after initialization;
- initialization does not automatically fill available AI slots;
- display-name changes succeed in lobby and fail in initialized/closed rooms;
- at least 1 connected human required for initialization;
- initialization fails with only reconnecting humans;
- initialization succeeds with at least one connected human;
- initialized roster preserves reconnecting and left presence without removing or replacing players;
- initialized roster cannot insert/delete player rows;
- join after initialization fails;
- host transfer on voluntary departure;
- host transfer on grace expiry;
- grace expiry in a lobby closes the room if no human remains;
- temporary no-host state when no connected human is eligible;
- previous-host reconnect restores host only before grace expiry;
- expired or voluntarily departed hosts cannot reconnect or reclaim hosting;
- another-human reconnect resolves no-host by oldest connected join order;
- reconnect reclaiming exact player ID and slot;
- grace expiry permanently invalidates credential and blocks reclamation of identity or reused slot;
- concurrent reconnect and lobby join/AI allocation cannot race slot reuse;
- reconnect with an unknown or expired credential fails;
- reconnect request after the PostgreSQL grace deadline fails even if reconciliation has not run;
- reconnect transaction starts before grace expiry but waits for the room lock until after expiry, then expires atomically and rejects;
- expired reconnect atomically performs host transfer or lobby closure in the same room transaction;
- reconnection does not create a duplicate player;
- disconnected host remains host until expiration;
- final human leaves and closes an empty lobby;
- stale revision/events cannot decrease room revision;
- room mutations serialize across two independent sessions;
- snapshot and WebSocket events reflect one committed state.

### 19.3 WebSocket Integration Tests

- exchange a reconnect credential for a valid short-lived WebSocket ticket;
- connect with a valid unused ticket;
- reject invalid, expired, or reused tickets;
- reject wrong-room and wrong-player tickets;
- atomically reject simultaneous ticket reuse from multiple backend instances;
- validate tickets successfully on any backend instance while PostgreSQL permits only one consumer;
- reject reconnect credentials in the WebSocket URL or handshake URL;
- verify tickets are absent from browser history, local storage, room snapshots, and logs;
- receive snapshot after connection;
- receive player join/presence/host/init/close events;
- receive no credential data in broadcasts;
- reconnecting socket updates presence;
- snapshot request repairs a missed event;
- invalid mutation intent is rejected.

### 19.4 Frontend Tests

- create/join lobby UI;
- room code formatting;
- human/AI roster rendering;
- host-only controls;
- reconnect state;
- expired slot and identity are never reclaimable;
- ticket is retained only in memory for the one connection attempt;
- initialized locked state;
- WebSocket snapshot reconciliation;
- no host controls for a non-host.

### 19.5 Verification Gate

Before Feature 4 is declared complete:

- all existing and new backend unit tests pass;
- integration tests pass against `pokedraft_test`;
- `ruff check .` passes;
- frontend tests pass;
- `tsc -b && vite build` passes;
- migrations upgrade and downgrade cleanly;
- no Feature 4 dependencies or code implement auction behavior.

---

## 20. Acceptance Criteria

- [ ] **AC-1:** A room is created with a unique 6-character code and slot 1 assigned to the creator; creator becomes host.
- [ ] **AC-2:** A room never has more than 8 active players; concurrent joins do not cause duplicate slots or over-allocation.
- [ ] **AC-3:** A room cannot initialize with no connected human, including with only reconnecting humans, and cannot initialize a second time.
- [ ] **AC-4:** The host can add/remove AI only in `lobby`; AI cannot be added or removed after initialization.
- [ ] **AC-5:** Host-only operations reject mutations when the credential is not for the current host.
- [ ] **AC-6:** Voluntary host departure immediately transfers host to the oldest connected human.
- [ ] **AC-7:** Host disconnection preserves host identity through grace. Expiry marks the host left and transfers to the oldest connected human or creates no-host; reconnect after expiry or voluntary departure is rejected.
- [ ] **AC-8:** Reconnect returns the original player ID and slot and never creates a duplicate identity.
- [ ] **AC-8A:** Grace expiry atomically invalidates reconnect credentials and locks the expired identity/slot out of reuse; reconnect and slot allocation cannot race.
- [ ] **AC-8B:** Every reconnect first acquires the room lock, then compares `reconnect_grace_expires_at` with PostgreSQL `clock_timestamp()` or an equivalent post-lock wall-clock timestamp; a reconnect transaction that starts before expiry but acquires the lock after expiry is rejected and atomically invalidates the credential, transitions presence to `left`, and applies host transfer or lobby closure in the same transaction.
- [ ] **AC-9:** Initialization atomically locks the roster, status, and revision; direct player insert/delete is rejected.
- [ ] **AC-10:** Room mutations are serialized by PostgreSQL and are correct across multiple backend sessions.
- [ ] **AC-11:** REST and WebSocket responses include authoritative revisions and never expose credential secrets or hashes.
- [ ] **AC-11A:** WebSocket tickets are consumed atomically once, reject expired/consumed/wrong-room/wrong-player use, and remain effective across multiple backend instances.
- [ ] **AC-11B:** Credentials, tickets, and their hashes are absent from reverse-proxy, application, monitoring, browser-history, storage, snapshot, and broadcast surfaces.
- [ ] **AC-12:** WebSocket reconnect/missed-event scenarios recover using snapshots.
- [ ] **AC-13:** Room lifecycle transitions reject invalid joins and mutations with stable error codes.
- [ ] **AC-14:** Existing Pokémon catalog and valuation behavior remains unchanged.
- [ ] **AC-15:** All unit, integration, migration, lint, frontend test, type-check, and build gates pass.
- [ ] **AC-16:** Room codes use exactly 6 characters from `ABCDEFGHJKLMNPQRSTUVWXYZ23456789`, with uniqueness enforced by PostgreSQL and deterministic collision handling.
- [ ] **AC-17:** Human names are optional, receive a server fallback, and can change only in `lobby`; room creation automatically fills open slots with AI, and a human joining a full lobby atomically replaces the lowest-slot AI.
- [ ] **AC-18:** Reconnect credentials are never in WebSocket URLs or broadcasts; a short-lived single-use ticket is required for WebSocket authentication.
- [ ] **AC-19:** Reconnecting humans are not counted as connected; initialization requires at least one connected human.
- [ ] **AC-20:** Host transfer supports a temporary no-host state. A host reconnect within grace restores the retained host identity; no-host is resolved by assigning the oldest connected eligible human.
- [ ] **AC-21:** Initialized-room departure changes membership/presence and host state only; it never executes Feature 5 auction continuation behavior.

---

## 21. Unresolved Decisions

The following decisions are intentionally unresolved and must be approved before implementation planning:

1. **WebSocket close-code mapping:** exact close codes and application reason strings.
2. **Final naming and route casing:** exact REST route and JSON field names may be settled during implementation planning.
3. **Exact HTTP credential/ticket header representation:** whether reconnect credentials and tickets use a dedicated Authorization scheme or existing HTTP conventions. The security and lifetime behavior is finalized.
4. **Exact WebSocket ticket handshake representation:** the ticket will use a browser-safe connection-time handshake mechanism that does not place secrets in the URL. The exact mechanism may be selected during implementation planning.

---

## 22. Proposed Scope Summary

Feature 4 adds a PostgreSQL-backed room aggregate, stable room-player identity, host/AI lobby permissions, presence and reconnect lifecycle, atomic roster initialization, REST APIs, WebSocket snapshots/events, and React lobby foundations. It does not implement auction execution.
