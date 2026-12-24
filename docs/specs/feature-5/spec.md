# Feature 5 — Auction Core

**Status:** Phase 1 contract freeze — ready for implementation planning  
**Depends on:** Features 1–4  
**Out of scope:** AI bidding strategies (Feature 6), full auction UI, valuation calculation, and changes to room membership or host transfer.

## 1. Purpose and authority

Feature 5 runs the authoritative Pokémon auction in a Feature 4 room whose status is `initialized`. PostgreSQL is the source of truth for auction state, accepted bids, deadlines, budgets, reservations, roster allocations, action history, and revisions. REST commands request mutations; WebSocket messages report committed results and snapshots. No client timer, player ID, host flag, bid ordering, or declared winner is authoritative.

Auction state is separate from room state. Feature 4 owns room membership, player identity, host election, and presence. Feature 5 owns auction execution, auction pause/resume due to bidder availability, lot results, and auction completion. An auction mutation does not increment `rooms.room_revision` or change `rooms.status`.

## 2. Frozen gameplay rules

The following are locked for Feature 5:

- A room has at most eight participants. Each auction participant starts with 1,000 credits.
- A completed roster contains exactly ten Pokémon; no roster may contain more than ten.
- Bidding is ascending. The first accepted bid must meet the opening bid; each later bid must be at least five credits above the current high bid.
- Lots initially last 60 seconds. Opening a lot and every accepted bid set its deadline to PostgreSQL time plus 60 seconds. There is no extension cap.
- Bid presets are +5, +10, and +25 credits; custom bids are supported and must be integer multiples of five.
- Before a lot has a high bidder, the UI offers a bid-at-opening action and presets at `opening_bid + 5`, `opening_bid + 10`, and `opening_bid + 25`. After a high bid exists, presets are relative to that high bid.
- Pokémon uniqueness is by `pokemon_id`, which identifies an individual form. Mega forms have different IDs and are separate draft entries.
- Opening bids come from one pinned Feature 3 valuation snapshot, are in the range 10–150, and are not recalculated by the auction engine.
- An eligible `insufficient_data` valuation has `base_bid = NULL` and receives an opening bid of 10 credits.
- PASS applies until another participant submits a valid bid. PASS does not reset a timer. The current leader cannot PASS.
- AI participants receive auction participant rows and the same 1,000-credit starting budget but cannot bid in Feature 5.
- When human rosters are complete but AI seats remain, the auction enters `awaiting_ai`.
- If AI seats remain but the pool is already exhausted before they can be filled, the auction enters `incomplete`, not `awaiting_ai`.
- If all eligible human bidders disconnect, the auction enters `awaiting_players` and preserves the remaining lot time. Other connected eligible humans continue bidding when at least one remains connected.
- If a permanently departed player leads an open lot, void that lot, release its reservation, and preserve its accepted bid history.
- Every Pokémon gets one initial attempt and no more than two retries. Retries are run in separate rounds after the preceding round finishes.
- Every opened lot consumes an attempt, including a lot later voided for permanent departure or room closure.
- The connected, authorized host may create and start the auction. After start, the host cannot alter queue order, bids, deadlines, awards, budgets, or roster results.
- If the unique eligible pool is exhausted before the applicable rosters are complete, finish as `incomplete`. Preserve all settled roster entries and credits.

## 3. Verified Feature 1–4 compatibility

This section records the existing contracts Feature 5 must consume; it does not propose changes to them.

### 3.1 Valuation snapshot and pool membership

The actual Feature 3 schema is in `backend/app/models/valuation.py` and `backend/app/models/pokemon_data.py`:

- `ValuationVersion` has integer `id`, `dataset_version_id`, `ruleset`, `formula_version`, `config`, and `is_active`. There is a unique `(id, dataset_version_id)` key and a partial unique active version per `(dataset_version_id, ruleset)`.
- `PokemonValuation` has `valuation_version_id`, `dataset_version_id`, `pokemon_id` (`String(96)`), `status`, and nullable integer `base_bid`. It is unique on `(valuation_version_id, pokemon_id)`.
- Composite foreign keys bind a valuation to its valuation version and dataset, and to the form `(dataset_version_id, pokemon_id)`.
- `PokemonEligibility` is unique on `(dataset_version_id, pokemon_id, ruleset)`.

`create_valuation_snapshot()` in `backend/app/services/valuation.py` chooses the active `DatasetVersion`, then selects eligibility IDs with the exact predicate `dataset_version_id = active_dataset.id AND ruleset = requested_ruleset`. **The implementation does not filter `PokemonEligibility.status`.** It queries competitive stats for that dataset and ruleset, computes one valuation row for each selected eligibility ID, and marks all-null metrics `insufficient_data` with a null `base_bid`. The current Feature 3 spec describes the same snapshot membership rule; it does not define a separate status filter.

Feature 5 therefore freezes the following pool query:

1. In one transaction, select the single active dataset and its active `ValuationVersion` for server-configured ruleset `champions-md`.
2. Pin the returned valuation version and dataset IDs.
3. Select every `PokemonValuation` row with that exact `valuation_version_id`; do not re-query the later active version and do not add a different eligibility-status filter.
4. Treat those snapshot rows as the complete valuation cohort. For audit/display, join `PokemonEligibility` and `PokemonForm` using the pinned dataset ID, `pokemon_id`, and the valuation version’s ruleset. Do not filter the cohort by `PokemonEligibility.status`; the current Feature 3 builder does not do so.
5. Copy the source valuation status and base bid into the pool. Use `base_bid` for `valued`; use 10 for `insufficient_data`.

This preserves Feature 3's actual snapshot relationship and does not invent an eligibility status or mutate the valuation tables. If Feature 3 later changes how it builds eligible IDs, a new valuation version naturally captures that cohort.

### 3.2 Room and participant representation

The actual room models are in `backend/app/models/room.py`; room service and HTTP routes are in `backend/app/services/room.py` and `backend/app/api/room.py`.

- `Room.status` is `lobby`, `initialized`, or `closed`; `room_revision` is a nonnegative `BigInteger`.
- `RoomPlayer` has UUID `id`, UUID `room_id`, `kind` (`human` or `ai`), `slot`, `join_order`, `presence` (`connected`, `reconnecting`, or `left`), `is_host`, `roster_locked_at`, and `left_at`.
- A room player has a composite unique key `(room_id, id)`. The schema prevents AI hosts and reconnect hashes on AI players. In initialized rooms the roster remains locked; a departed member remains a player row with `presence = left`.
- Room initialization requires at least one human with `presence = connected` and a valid active presence session. It locks every non-left room player, including reconnecting humans and AI seats. It does not replace them.
- Feature 4 host identity is `rooms.host_player_id` and the matching `RoomPlayer.is_host`; a temporary no-host state is valid.

### 3.3 Credential and presence resolution

- Human reconnect credentials are bearer credentials over HTTPS. The room service hashes them with SHA-256 and compares hashes to resolve a human `RoomPlayer`; client player IDs are not credentials.
- WebSocket tickets are short-lived, single-use, hashed in `room_ws_tickets`, and bound to room, player, and `connection_session_id`. The ticket exchange route is `/api/rooms/{room_code}/ws-ticket`.
- The WebSocket route is `/api/ws/rooms/{room_code}`. Its current authenticate message requires exactly `type`, `ticket`, and `connection_session_id`.
- Ticket consumption atomically marks the ticket used, creates/reactivates the matching `RoomPresenceSession`, sets a lease using PostgreSQL `clock_timestamp()`, and marks the player connected.
- A presence session is valid only when `disconnected_at IS NULL AND lease_expires_at > clock_timestamp()`. Multiple sessions may belong to one human. Closing a socket closes only its matching session; the player enters `reconnecting` only when no valid session remains.
- Feature 5 must reuse these identity and presence rules. A reconnect credential by itself authorizes identity but does not establish connected status.

### 3.4 Existing notification and WebSocket behavior

`backend/app/services/room.py` calls `pg_notify('pokedraft_room_events', payload)` inside each room mutation transaction. PostgreSQL delivers the notification only after commit. The current payload carries `room_id`, `room_revision`, `event_type`, `event_id` (`room_id:room_revision`), and timestamp.

`backend/app/services/room_notifications.py` opens a reconnectable `LISTEN` connection, loads an authoritative room snapshot after notification, and forwards it to sockets held locally by that process. The room event envelope has `room_id`, `room_revision`, `event_id`, `event_type`, `timestamp`, and snapshot/error payload. Current room events are filtered to the approved `room.*` set; auction events need an additive, namespaced extension. Room revision alone cannot identify auction changes.

## 4. Auction behavior

### 4.1 Creation and start

1. Only a connected human who is the current host in locked PostgreSQL room state may create or start an auction.
2. Creation is allowed once per initialized room. It snapshots all room roster rows that were locked at initialization, including a member who has since become `left`. It records the member's original `player_id` and kind; it does not create new room players.
3. Every participant row receives a 1,000-credit starting grant, including AI and already-departed roster members. A left player is ineligible to bid and is excluded from the human completion quorum.
4. The server pins the active valuation version as described in §3.1. Clients cannot select the dataset, valuation version, ruleset, or pool.
5. Creation enters `ready`; it creates no active deadline. The current host starts it in a separate request. Start opens the first lot and starts its 60-second deadline atomically.
6. Only one auction may ever be created per room. A terminal auction is not restarted.
7. If the pinned valuation snapshot has zero pool items, creation records an `incomplete` auction with reason `pool_exhausted`; participant grants and the empty pool snapshot remain auditable. A nonzero but undersized pool is used until exhausted, then the auction becomes `incomplete`.

### 4.2 Bid and PASS rules

- A bidder must be an auction human participant whose room player is not `left` and who has at least one valid active `RoomPresenceSession`.
- AI seats cannot bid or PASS in Feature 5.
- The request must identify the current `lot_id` and provide `expected_auction_revision`.
- The first bid must be at least `opening_bid`; the minimum later bid is `current_high_bid + 5`.
- Bid amounts are positive integer multiples of five. A bid cannot exceed available credits after reserving 10 credits for each roster slot that remains after the current purchase. The current high bid is a reservation, not yet a debit.
- The current leader cannot bid again against their own bid. An outbid former leader may bid again if otherwise eligible.
- A PASS is recorded for the actor and lot. A later valid bid by a different participant clears that actor's pass restriction. A pass restriction does not clear because of a PASS, rejection, or the actor's own action.
- Repeating PASS with a new key while the player remains passed returns `409 PLAYER_PASSED`; it creates no action and does not increment a revision.
- If every participant passes without a bid, no early close occurs; the lot expires at its deadline and is unsold.
- A valid bid accepted before the deadline sets `deadline_at = clock_timestamp() + interval '60 seconds'`, including the first accepted bid.

### 4.3 Budget reservation and settlement

- The open lot's `(leader_player_id, current_high_bid)` is the sole live reservation. There is only one open lot per auction, so no separate reserve table or multi-lot reservation model is needed.
- For a participant with `R` allocated Pokémon, the maximum accepted bid is `max(0, available_credits - 10 * (10 - R - 1))`. This preserves at least the 10-credit opening floor for each remaining slot after the current purchase. The database service enforces this limit for human and AI bids; the snapshot exposes it as `max_bid`.
- A candidate bidder must have enough unspent budget for their proposed bid and the completion reserve. The current leader cannot bid, so an accepted new leader has no existing reservation to replace. Updating the open lot's leader atomically releases the old leader's implicit reservation.
- On award, in the same transaction:
  1. lock and verify the open lot and participant;
  2. insert one negative credit-ledger purchase entry for the winning amount;
  3. increment settled spending;
  4. insert one roster allocation;
  5. close the lot as awarded and mark the pool item sold.
- Unique constraints prevent duplicate purchase settlement or allocation. The winning amount is the final accepted high bid.
- Unsold or voided lots do not debit credits. A voided lot retains all accepted bid/action history; its reservation disappears when it ceases to be open.
- Existing settled roster rows and ledger entries are immutable. There is no rollback of prior purchases when an auction becomes incomplete.

### 4.4 Queue and re-auctions

- At creation, persist one server-generated shuffled initial order for every pool item. The order must not be regenerated during retry or crash recovery.
- Process each initial item once. Unsold items become candidates for retry round 1, which starts only after the initial round is fully resolved. Retry round 2 starts only after retry round 1 is fully resolved.
- Retry order is generated server-side and persisted at the start of each retry round. Each item has at most three lots total (`attempt_no` 1, 2, or 3).
- After an unsold or voided first/second attempt, the Pokémon returns to the available pool for the next permitted round. After its third unsuccessful/void attempt, it becomes exhausted for this auction.
- Do not expose future queue order to clients. Expose the current Pokémon and aggregate remaining counts.
- If the pool is exhausted while required human rosters remain incomplete, enter `incomplete`. Unallocated Pokémon remain unallocated; all completed rosters and settled credits remain unchanged.

### 4.5 Presence, departure, and AI handoff

- Presence eligibility is evaluated from the locked room row and the Feature 4 presence-session table, using PostgreSQL clock time. `connected` without a valid lease is not sufficient.
- When at least one eligible human is connected, a disconnected player's bidding is disabled but the auction and other eligible human bidding continue.
- When the last eligible human disconnects, suspend the auction as `awaiting_players`. If a lot is open, clear its deadline and store `paused_remaining_ms = max(0, deadline_at - suspension_time)`; if its deadline is already due, settle it before suspending. On an eligible human reconnect, resume and set a new deadline to `clock_timestamp() + paused_remaining_ms`. If no lot is open, resume by opening the next lot.
- Once every eligible human has permanently departed, enter `incomplete`; AI seats do not keep Feature 5 running because they cannot bid here.
- If an open lot's leader transitions to `left`, void that lot atomically, release the reservation, retain its accepted bids, and requeue the Pokémon if attempts remain.
- If all human rosters reach ten and AI participants remain, enter `awaiting_ai` with no active timer. Feature 5 does not transition out of this state. Feature 6 may define a future, additive continuation.
- Enter `awaiting_ai` only while unallocated pool items remain for Feature 6; if the pool is exhausted while AI rosters are incomplete, enter `incomplete`.
- If the room is closed, no new auction commands are accepted. Mark a nonterminal auction `incomplete` with reason `room_closed`, void any open lot, and preserve prior awards and credits.
- Host departure or transfer follows Feature 4. A running auction does not require a host and the newly elected host receives no authority to alter outcomes.

## 5. State transitions

### 5.1 Auction session states

| From | Trigger and guard | To | Atomic effects |
|---|---|---|---|
| absent | Connected current host creates auction; room is initialized; active valuation exists | `ready` | Pin versions, snapshot roster and pool, write one 1,000-credit grant per participant, persist initial order |
| absent | Connected current host creates auction; pinned snapshot has no valuation rows | `incomplete` | Pin versions, snapshot roster, write participant grants, record `pool_exhausted`; create no lot |
| `ready` | Connected current host starts; at least one eligible connected human; pool exists | `running` | Open first lot; set 60-second database deadline |
| `ready` | Room closes before start | `incomplete` | Set reason `room_closed`; no lot or purchase |
| `ready` | All eligible humans permanently leave before start | `incomplete` | Record `no_eligible_humans`; no lot or purchase |
| `running` | At least one eligible human is connected | `running` | Continue bids/deadline/automatic lot progression |
| `running` | Zero eligible connected humans; current deadline is in the future | `awaiting_players` | Clear deadline and persist remaining time |
| `running` | Zero eligible connected humans; current deadline is due | `awaiting_players` | Settle due lot first, then suspend before opening another |
| `awaiting_players` | An eligible human reconnects and room remains initialized | `running` | Restore remaining time or open next lot; use database time |
| `running` or `awaiting_players` | All eligible humans permanently left before human rosters complete | `incomplete` | Void open lot; preserve history and settled state |
| `running` | All non-departed human rosters complete; AI seats remain; unallocated pool items remain | `awaiting_ai` | Stop timers; preserve remaining pool for future Feature 6 |
| `running` | All non-departed human rosters complete and no AI seats remain | `completed` | Set completion time; no active lot |
| `running` | No available Pokémon/attempts remain and any applicable human or AI roster is incomplete | `incomplete` | Record `pool_exhausted`; no rollback |
| `ready`, `running`, `awaiting_players`, `awaiting_ai` | Room closes | `incomplete` | Record `room_closed`; void open lot |
| `ready` | All eligible humans permanently leave | `incomplete` | Record `no_eligible_humans`; no lot or purchase |
| `completed`, `incomplete`, `awaiting_ai` | Feature 5 command | unchanged | No restart or host override |

`awaiting_ai` is intentionally a Feature 6 handoff and is terminal for client-initiated Feature 5 requests. Room closure may still move it to `incomplete`. No `paused_by_host`, `cancelled_by_host`, or host-controlled lot transition exists.

### 5.2 Lot states

| From | Trigger | To | Effects |
|---|---|---|---|
| not created | Queue selects an available pool item | `open` | Create next `attempt_no`; set opening bid and deadline |
| `open` | Valid bid | `open` | Replace leader/high bid; reset deadline |
| `open` | PASS | `open` | Record PASS; deadline and leader unchanged |
| `open` | Deadline reached with leader | `awarded` | Settle ledger and roster atomically |
| `open` | Deadline reached without leader | `unsold` | No debit; requeue if retries remain |
| `open` | Leader permanently departs, room closes, or another approved void condition occurs | `voided` | No debit; preserve history; release reservation; requeue if attempts remain |
| `open` | All eligible humans disconnect before deadline | `open` | Keep lot open but set no deadline and persist remaining time; auction becomes `awaiting_players` |
| paused `open` | Eligible human returns | `open` | Restore deadline from remaining time |
| `unsold` or `voided` | Another permitted round begins | new lot attempt | Create a new lot with the next attempt number |
| `awarded` or third failed attempt | Any command | unchanged | Terminal for that Pokémon in this auction |

## 6. Database schema and constraints proposal

Migration: `0005_feature_5_auction_core`, down-revision `0004_feature_4_room_management`. Use PostgreSQL `UUID`, `BIGINT`, `INTEGER`, `SMALLINT`, `TIMESTAMPTZ`, `JSONB` where appropriate, and text status columns with named `CHECK` constraints, matching existing migration conventions.

### 6.1 `auction_sessions`

One auction per room.

- Columns: `id UUID PK`, `room_id UUID NOT NULL UNIQUE`, `valuation_version_id INTEGER NOT NULL`, `dataset_version_id INTEGER NOT NULL`, `status`, `auction_revision BIGINT NOT NULL`, `last_action_sequence BIGINT NOT NULL`, creator player ID, `created_at`, `started_at`, `completed_at`, and `completion_reason`.
- FK `room_id -> rooms.id ON DELETE RESTRICT`; check room is `initialized` at creation in the service/transaction.
- FK `(valuation_version_id, dataset_version_id) -> valuation_versions(id, dataset_version_id) ON DELETE RESTRICT`, using the existing Feature 3 unique key. Derive and verify ruleset/formula from that version; do not add or assume a Feature 3 field.
- `status` check: `ready`, `running`, `awaiting_players`, `awaiting_ai`, `completed`, `incomplete`.
- Checks: revision and action sequence nonnegative; timestamp/status invariants; `completed` and `incomplete` have completion time/reason. Completion reasons include `rosters_complete`, `pool_exhausted`, `no_eligible_humans`, and `room_closed`. `UNIQUE(id, room_id)` and `UNIQUE(id, valuation_version_id)` support child composite FKs.
- A database transition trigger permits only §5.1 transitions. `awaiting_ai` has no client-initiated Feature 5 outgoing transition; room closure may move it to `incomplete`, and Feature 6 may later define an additive resume transition.

### 6.2 `auction_participants`

- Columns: `auction_id`, `room_id`, `player_id` UUIDs, `kind_snapshot`, display-name snapshot, `starting_credits INTEGER`, `spent_credits INTEGER`, `roster_count SMALLINT`, and `participation_status`.
- Primary/unique keys: `(auction_id, player_id)` and `(auction_id, room_id, player_id)`.
- FKs `(auction_id, room_id) -> auction_sessions(id, room_id)` and `(room_id, player_id) -> room_players(room_id, id)`.
- `kind_snapshot IN ('human','ai')`; `starting_credits = 1000`; `0 <= spent_credits <= starting_credits`; `0 <= roster_count <= 10`; status in `eligible`, `departed`, `complete`.
- `participation_status` is `complete` when roster count is ten; otherwise it is `departed` when the corresponding room player is `left`, and `eligible` in all other cases. Presence itself is not copied.
- At creation, copy all locked room participants and verify `kind_snapshot = room_players.kind`. Presence remains sourced from `room_players` and `room_presence_sessions`, not from a duplicate auction presence column.

### 6.3 `auction_pool_items`

- Columns: `auction_id`, `valuation_version_id`, `pokemon_id VARCHAR(96)`, source valuation `status`, nullable copied `source_base_bid`, non-null `opening_bid`, `initial_queue_order`, nullable retry round/order fields, `attempt_count SMALLINT`, and pool state.
- Unique `(auction_id, pokemon_id)`; unique initial order per auction; unique retry position per `(auction_id, retry_round)` where retry round is non-null.
- FKs `(auction_id, valuation_version_id) -> auction_sessions(id, valuation_version_id)` and `(valuation_version_id, pokemon_id) -> pokemon_valuations(valuation_version_id, pokemon_id)`.
- `status IN ('valued','insufficient_data')`; `valued` requires source base bid; `insufficient_data` requires null source base bid and `opening_bid = 10`.
- `10 <= opening_bid <= 150 AND opening_bid % 5 = 0`; `0 <= attempt_count <= 3`; pool state in `available`, `in_progress`, `sold`, `exhausted`.
- The existing `pokemon_valuations` composite FKs guarantee the valuation row belongs to its dataset and a specific `pokemon_forms.id`. Pool uniqueness by `pokemon_id` makes Mega forms distinct where they have distinct IDs.

### 6.4 `auction_lots`

- Columns: `id UUID PK`, `auction_id`, `pokemon_id`, `attempt_no`, state, opening bid, nullable current high bid/leader, nullable winner, `opened_at`, nullable `deadline_at`, nullable `paused_remaining_ms`, `closed_at`.
- Unique `(auction_id, id)` and `(auction_id, pokemon_id, attempt_no)`.
- FK `(auction_id, pokemon_id) -> auction_pool_items(auction_id, pokemon_id)`.
- FK `(auction_id, leader_player_id)` and `(auction_id, winner_player_id)` to auction participants. Winner nullable.
- Check `attempt_no BETWEEN 1 AND 3`; opening/current bid are multiples of five; current bid is at least opening bid and at most 1,000.
- State check: `open`, `awarded`, `unsold`, `voided`. A lot row is created only when it opens. Open rows have no `closed_at`; terminal rows have `closed_at` and no deadline. An open row has either a deadline and no paused time, or null deadline and nonnegative paused time.
- A partial unique index on `auction_id WHERE state = 'open'` enforces at most one open lot. The current lot is queried by this index; no denormalized current-lot pointer or cross-table circular FK is required.
- A deferred constraint trigger verifies awarded lots have a winner equal to their last leader and non-awarded lots have no winner.

### 6.5 `auction_bids` and `auction_actions`

`auction_bids` is the accepted-bid record; rejected bids are not part of bid history.

- `auction_bids`: UUID ID, auction/lot/player IDs, positive integer amount, per-lot bid sequence, accepted database timestamp, and action UUID. Composite FKs bind the lot and participant to the same auction; a deferred FK binds the action UUID to its action row. Unique `(lot_id, bid_sequence)` and unique action ID. Check amount is an integer multiple of five.
- `auction_actions`: UUID `event_id` PK, `auction_id`, global `action_sequence`, `auction_revision`, action type, nullable actor, lot ID, amount/details, and `created_at` from `clock_timestamp()`. FKs bind non-null actors and lots to the same auction. Unique `(auction_id, action_sequence)`. Actions include creation/start, lot open/award/unsold/void, accepted bid, PASS, participant eligibility change, and auction-state change.
- Action rows are append-only and contain no credentials, tickets, hashes, or authorization headers. They are the durable history for REST recovery, not an event broker or a replacement for the authoritative auction rows.
- A transaction may create multiple action rows with one `auction_revision`; every action has a different `event_id` and `action_sequence`.

### 6.6 `auction_roster` and `auction_credit_ledger`

- `auction_roster`: auction/room/player/Pokémon/lot IDs and award timestamp. Unique `(auction_id, pokemon_id)`, `(auction_id, lot_id)`, and `(auction_id, player_id, pokemon_id)`. Composite FKs bind to the participant and lot. A deferred constraint trigger verifies the lot is awarded to this participant for this Pokémon. An insert trigger locks/updates `auction_participants.roster_count` and rejects an eleventh Pokémon; roster rows cannot be deleted in normal operation.
- `auction_credit_ledger`: UUID ID, auction/player/lot IDs, entry type, signed integer delta, timestamp. Composite FKs bind participant and (for purchase entries) lot to the same auction. A unique partial index permits one `grant` per participant and one `purchase` debit per lot. Check grants are `+1000`; purchases are negative integer multiples of five. A deferred constraint trigger verifies each purchase matches its awarded lot's winner and amount.
- `spent_credits` is a cache updated in the same transaction as ledger writes. A deferred constraint trigger verifies it equals the sum of settled purchase debits (the initial grant is not spending). `reserved_credits` is derived from the one open lot's leader/high bid, not stored separately. `available_credits = starting_credits - spent_credits - reserved_credits`.

### 6.7 `auction_requests` (idempotency)

- Columns: `room_id`, `player_id`, operation, UUID idempotency key, canonical request hash, nullable auction ID, response status/body JSONB, and completion time.
- Unique `(room_id, player_id, operation, idempotency_key)`. FK `(room_id, player_id) -> room_players(room_id, id)` binds the actor to that room; `auction_id`, when non-null, references `auction_sessions.id`. No credential is stored.
- A request-body fingerprint is computed from the validated canonical method/path/body. Idempotency response JSON contains only the normal response, never credentials.

## 7. REST contracts

All routes are mounted under `/api`; use the existing room-code path convention and bearer reconnect credential. Resolve the actor by credential hash in the named room, then check current host or bidder permissions from locked server state. Do not accept `player_id`, `host_player_id`, room ID, valuation ID, bid leader, deadline, or result as client authority.

| Method and route | Access | Purpose |
|---|---|---|
| `POST /api/rooms/{room_code}/auction` | Connected current host | Create and pin one auction; returns `201` and `ready` snapshot |
| `POST /api/rooms/{room_code}/auction/start` | Connected current host | Start the ready auction; returns `200` and running snapshot |
| `GET /api/rooms/{room_code}/auction` | Authenticated room participant | Read authoritative snapshot |
| `POST /api/rooms/{room_code}/auction/bids` | Connected human auction participant | Submit a bid |
| `POST /api/rooms/{room_code}/auction/pass` | Connected human auction participant | PASS the current lot |
| `GET /api/rooms/{room_code}/auction/history` | Authenticated room participant | Page the durable action history |

`POST` mutations require `Idempotency-Key: <UUID>`. The key scope is `(room_id, actor_player_id, operation, key)`; a key used for `bid` is independent of the same key used for `pass` or `start`.

### 7.1 Create and start

Create body is `{}`. It selects active `champions-md` valuation server-side, writes all participant grants, persists the pool/order, and returns `201 AuctionSnapshotOut` with `status = "ready"`, `auction_revision = 1`, `current_lot = null`, and the first `auction.created` action. `participants` contains the complete participant array and `pool_summary` has the §7.2 shape.

```json
{
  "auction_id": "uuid",
  "room_id": "uuid",
  "room_code": "ABC234",
  "status": "ready",
  "auction_revision": 1,
  "last_action_sequence": 1,
  "valuation": {
    "dataset_version_id": 1,
    "valuation_version_id": 1,
    "ruleset": "champions-md",
    "formula_version": "v1"
  },
  "server_time": "2026-12-23T00:00:00Z",
  "participants": [
    {
      "player_id": "uuid",
      "kind": "human",
      "display_name": "Player",
      "presence": "connected",
      "participation_status": "eligible",
      "starting_credits": 1000,
      "spent_credits": 0,
      "reserved_credits": 0,
      "available_credits": 1000,
      "roster_count": 0,
      "roster": []
    }
  ],
  "current_lot": null,
  "pool_summary": {
    "total_count": 382,
    "available_count": 382,
    "sold_count": 0,
    "exhausted_count": 0,
    "retry_round": 0
  }
}
```

The numeric IDs above are examples, not constants. Start body:

```json
{"expected_auction_revision": 1}
```

Start response is the same snapshot shape with status `running`, incremented revision, and `current_lot`.

### 7.2 Auction snapshot

`GET /auction` returns `AuctionSnapshotOut` with this exact field structure:

```json
{
  "auction_id": "uuid",
  "room_id": "uuid",
  "room_code": "ABC234",
  "status": "running",
  "auction_revision": 2,
  "last_action_sequence": 3,
  "valuation": {
    "dataset_version_id": 1,
    "valuation_version_id": 1,
    "ruleset": "champions-md",
    "formula_version": "v1"
  },
  "server_time": "2026-12-23T00:00:00Z",
  "created_at": "2026-12-23T00:00:00Z",
  "started_at": "2026-12-23T00:00:00Z",
  "completed_at": null,
  "completion_reason": null,
  "participants": [
    {
      "player_id": "uuid",
      "kind": "human",
      "display_name": "Player",
      "presence": "connected",
      "participation_status": "eligible",
      "starting_credits": 1000,
      "spent_credits": 0,
      "reserved_credits": 0,
      "available_credits": 1000,
      "roster_count": 0,
      "roster": []
    }
  ],
  "current_lot": {
    "lot_id": "uuid",
    "pokemon_id": "form-id",
    "display_name": "Pokémon form name",
    "attempt_no": 1,
    "opening_bid": 10,
    "current_high_bid": null,
    "leader_player_id": null,
    "minimum_next_bid": 10,
    "deadline_at": "2026-12-23T00:01:00Z",
    "paused_remaining_ms": null,
    "accepted_bid_count": 0
  },
  "pool_summary": {
    "total_count": 382,
    "available_count": 381,
    "sold_count": 0,
    "exhausted_count": 0,
    "retry_round": 0
  }
}
```

`participants[].presence` is the current Feature 4 `RoomPlayer.presence`; `reserved_credits` is the open-lot high bid for its leader and zero otherwise; `available_credits = starting_credits - spent_credits - reserved_credits`. Each roster item is `{pokemon_id, display_name, lot_id, amount, awarded_at}`. `current_lot` is either null or the lot shape below. `pool_summary.retry_round` is `0`, `1`, or `2`; no future queue order is exposed.

The numeric IDs/count above are examples, not constants. `server_time` is read from PostgreSQL using `clock_timestamp()`.

Current-lot shape:

```json
{
  "lot_id": "uuid",
  "pokemon_id": "form-id",
  "display_name": "Pokémon form name",
  "attempt_no": 1,
  "opening_bid": 10,
  "current_high_bid": null,
  "leader_player_id": null,
  "minimum_next_bid": 10,
  "deadline_at": "2026-12-23T00:01:00Z",
  "paused_remaining_ms": null,
  "accepted_bid_count": 0
}
```

Do not expose future queue order. The snapshot is authoritative and does not embed the entire action history.

For an open lot with no accepted bid, `current_high_bid` and `leader_player_id` are null and `minimum_next_bid = opening_bid`. Otherwise `minimum_next_bid = current_high_bid + 5`. For a suspended open lot, `deadline_at` is null and `paused_remaining_ms` is a nonnegative integer.

### 7.3 Bid

Request:

```json
{
  "lot_id": "uuid",
  "amount": 15,
  "expected_auction_revision": 2
}
```

Success response (`201`):

```json
{
  "accepted": true,
  "action": {
    "event_id": "uuid",
    "action_sequence": 4,
    "auction_revision": 3
  },
  "snapshot": {}
}
```

`snapshot` is the full `AuctionSnapshotOut` from §7.2. `amount` must be a JSON integer, not a string or decimal.

### 7.4 PASS

Request:

```json
{
  "lot_id": "uuid",
  "expected_auction_revision": 2
}
```

Success response (`200`):

```json
{
  "accepted": true,
  "action": {
    "event_id": "uuid",
    "action_sequence": 5,
    "auction_revision": 4
  },
  "snapshot": {}
}
```

`snapshot` is the full `AuctionSnapshotOut` from §7.2. A repeated successful request with the same idempotency key replays the original response without a second action or revision increment.

### 7.5 Action history and reconnect

`GET /api/rooms/{room_code}/auction/history?after_sequence=0&limit=100` returns actions after (exclusive) `after_sequence`, in ascending global `action_sequence`. `after_sequence` is a nonnegative integer; `limit` is an integer from 1 to 200. `next_after_sequence` is null when no more rows exist:

```json
{
  "auction_id": "uuid",
  "auction_revision": 8,
  "last_action_sequence": 17,
  "items": [
    {
      "event_id": "uuid",
      "action_sequence": 4,
      "auction_revision": 3,
      "type": "bid_accepted",
      "created_at": "2026-12-23T00:00:12Z",
      "actor_player_id": "uuid",
      "lot_id": "uuid",
      "amount": 15
    }
  ],
  "next_after_sequence": 4
}
```

Accepted bids, PASS actions, lot outcomes, and state changes are returned; rejected requests are not history. Clients reconnect by fetching the authoritative snapshot and then paging history from their last action sequence (or zero when reconstructing all history). A page cursor is exclusive and is advanced to the last returned sequence. History pages are authorized room reads and expose no secrets.

## 8. Stable HTTP error contract

All auction errors use:

```json
{
  "code": "BID_TOO_LOW",
  "message": "The bid is below the minimum accepted amount.",
  "current_auction_revision": 3,
  "minimum_next_bid": 20,
  "snapshot": {}
}
```

`current_auction_revision`, `minimum_next_bid`, and `snapshot` are optional and included only when relevant. Do not include a snapshot on unauthenticated or not-found responses. Error messages are user-safe and stable enough for UI mapping. Auction request validation errors are normalized to this shape rather than exposing framework validation details.

| HTTP | Stable codes |
|---|---|
| 400 | `INVALID_REQUEST`, `INVALID_ROOM_CODE`, `INVALID_BID_AMOUNT`, `BID_NOT_MULTIPLE_OF_5`, `INVALID_IDEMPOTENCY_KEY` |
| 401 | `UNAUTHORIZED_PLAYER` |
| 403 | `HOST_REQUIRED`, `AI_CANNOT_BID`, `PLAYER_NOT_IN_ROOM` |
| 404 | `ROOM_NOT_FOUND`, `AUCTION_NOT_FOUND`, `LOT_NOT_FOUND` |
| 409 | `ROOM_NOT_INITIALIZED`, `AUCTION_ALREADY_EXISTS`, `AUCTION_NOT_READY`, `AUCTION_NOT_RUNNING`, `AUCTION_REVISION_CONFLICT`, `LOT_NOT_CURRENT`, `LOT_EXPIRED`, `BID_TOO_LOW`, `INSUFFICIENT_CREDITS`, `ROSTER_FULL`, `PLAYER_NOT_CONNECTED`, `PLAYER_LEFT`, `PLAYER_PASSED`, `CURRENT_LEADER_CANNOT_BID`, `CURRENT_LEADER_CANNOT_PASS`, `IDEMPOTENCY_KEY_REUSED`, `CONCURRENCY_CONFLICT` |
| 410 | `ROOM_CLOSED`, `AUCTION_TERMINAL` |
| 503 | `VALUATION_UNAVAILABLE`, `DATABASE_ERROR` |
| 500 | `AUCTION_OPERATION_FAILED` |

For a bid or PASS targeting the current lot, process idempotency first, then authenticate and lock the room/auction/lot. If its deadline is due, settle the lot and commit that state transition before checking the supplied revision or amount; return `409 LOT_EXPIRED` with the resulting snapshot. Do not accept that request against the next lot. The API layer must return the post-commit domain error rather than rolling back the settlement. A request targeting a different lot returns `409 LOT_NOT_CURRENT`.

Stale revision, closed lot, low bid, and budget errors include the latest snapshot where safe. Unknown database/internal errors are logged with exception class and correlation context only; no SQL, credentials, tickets, hashes, or stack details are returned to clients.

## 9. WebSocket event contract

Keep the existing `/api/ws/rooms/{room_code}` authentication contract and extend successful authenticated room sockets with auction snapshots/updates. The existing room snapshot and `room.*` event shapes remain unchanged. After authentication, send `room.snapshot`, then `auction.snapshot` if an auction exists. The existing `room.request_snapshot` intent returns the current room snapshot and, if present, auction snapshot. Bid and PASS remain REST-only; no new auction mutation intent is accepted.

Auction event envelope:

```json
{
  "room_id": "uuid",
  "room_revision": 12,
  "auction_id": "uuid",
  "auction_revision": 4,
  "event_id": "uuid:update:4",
  "event_type": "auction.update",
  "timestamp": "2026-12-23T00:00:12Z",
  "payload": {
    "snapshot": {},
    "changes": [
      {
        "event_id": "uuid",
        "action_sequence": 7,
        "type": "auction.lot_awarded",
        "lot_id": "uuid",
        "player_id": "uuid",
        "pokemon_id": "form-id",
        "amount": 150
      },
      {
        "event_id": "uuid",
        "action_sequence": 8,
        "type": "auction.lot_opened",
        "lot_id": "uuid",
        "pokemon_id": "another-form",
        "opening_bid": 10,
        "deadline_at": "2026-12-23T00:02:00Z"
      }
    ]
  }
}
```

`room_revision` is the current authoritative room snapshot revision. It is not incremented by auction changes. `auction_revision` is the auction-state revision; clients maintain it separately. The top-level update ID is `"{auction_id}:update:{auction_revision}"`, unique because each state-changing transaction increments the revision once. Each `changes[].event_id` is the persisted UUID of a distinct `auction_actions` row, so multiple semantic changes in one transaction remain individually unique. Snapshot IDs are `"{auction_id}:snapshot:{auction_revision}"`; repeated delivery of the same snapshot ID is an idempotent duplicate.

`changes[].type` is one of `auction.created`, `auction.started`, `auction.lot_opened`, `auction.bid_accepted`, `auction.pass_recorded`, `auction.lot_awarded`, `auction.lot_unsold`, `auction.lot_voided`, `auction.participant_changed`, or `auction.status_changed`. A snapshot’s `payload.snapshot` is the authoritative current state; change records explain the committed transaction and never carry secrets.

Change payloads are fixed as follows: `auction.created`/`auction.started` carry `status`; `auction.lot_opened` carries `lot_id`, `pokemon_id`, `attempt_no`, `opening_bid`, and `deadline_at`; `auction.bid_accepted` carries `lot_id`, `player_id`, `amount`, and `deadline_at`; `auction.pass_recorded` carries `lot_id` and `player_id`; `auction.lot_awarded` carries `lot_id`, `pokemon_id`, `player_id`, and `amount`; `auction.lot_unsold`/`auction.lot_voided` carry `lot_id`, `pokemon_id`, `attempt_no`, and `reason`; `auction.participant_changed` carries `player_id`, `presence`, and `participation_status`; `auction.status_changed` carries `status` and `completion_reason`. Optional values are omitted rather than replaced with client-provided values.

An auction error event is connection-specific and has a fresh UUID `event_id`, current `room_revision` and `auction_revision`, and `event_type: "auction.error"` with `payload: {"code": "...", "message": "..."}`. It does not increment a revision.

## 10. PostgreSQL revisions, notification, and recovery

- A successful state-changing auction transaction increments `auction_revision` exactly once. If it creates multiple actions (for example, awarding one lot and opening the next), all action rows use that new revision and distinct action IDs/sequences.
- Rejected requests and idempotent replays do not increment the revision. An expired request that settles a due lot increments once for the settlement transaction, then returns its error response.
- `rooms.room_revision` advances only for Feature 4 room mutations. Auction events carry both revision values; clients never compare an auction revision to a room revision.
- Every auction state transaction inserts its action rows and enqueues one compact `pg_notify()` in the same PostgreSQL transaction. Payload contains only room ID, auction ID, auction revision, first/last action sequence (or equivalent routing cursor), and event namespace. PostgreSQL sends it only after commit. Keep payload under the PostgreSQL NOTIFY limit and never include bid history, credentials, hashes, or ticket data.
- The Feature 4 listener/hub is extended additively to dispatch `auction.*` notifications, load the current room and auction snapshots and action rows from PostgreSQL, and forward to local room sockets. Each backend instance keeps only its own socket registry; PostgreSQL notification is the cross-instance coordination path.
- Listener notifications are not durable and may be missed, duplicated, delayed, or observed out of order. On listener startup/reconnect, reconcile local sockets with DB snapshots. Clients ignore duplicate action IDs and stale auction revisions. A gap causes an authoritative auction snapshot fetch plus paged action-history fetch from the last known action sequence.
- On WebSocket reconnect, authenticate through the existing HTTPS ticket exchange and socket handshake, get the room and auction snapshots, then fetch any missing action-history pages. This reconstructs the complete committed bid/PASS/lot history without assuming NOTIFY replay.
- No external broker or in-memory lock is required for cross-instance correctness.

## 11. Transaction, concurrency, and deadline rules

1. Use PostgreSQL transactions at `READ COMMITTED` with explicit row locks. Follow the lock order: room row, auction row, open lot row, participant rows ordered by player ID. Feature 4 room mutations also lock the room first, so room presence and host changes serialize with auction authorization.
2. Resolve and authorize the reconnect credential only inside the room-scoped transaction. For connected-only operations, require `presence = connected` and an active presence session with `disconnected_at IS NULL AND lease_expires_at > clock_timestamp()`.
3. Acquire all required locks before reading authoritative deadlines or balances. Use PostgreSQL `clock_timestamp()` after lock acquisition, never Python time, `now()`, or transaction-start `CURRENT_TIMESTAMP` for acceptance/deadline decisions.
4. Verify expected auction revision and current lot ID after lock acquisition. Two concurrent requests at the same revision serialize; the first valid mutation commits, and the next receives `AUCTION_REVISION_CONFLICT` and the current snapshot.
5. Bid validation, implicit reservation transfer, action insert, lot update, timer reset, revision increment, and notification enqueue are one transaction.
6. Lot award, roster insertion, spending/ledger write, pool state, action history, revision, and notification are one transaction. DB unique constraints protect against duplicate awards and debits.
7. An auction reconciler scans due lots and presence changes on every instance. Its server-side polling interval defaults to one second and is configurable; it rechecks state under the same locks before acting, so multiple workers may scan but only one commits a transition. Poll latency affects delivery time, not deadline correctness.
8. A bid arriving at or after `deadline_at` is never accepted. The request path itself settles an expired lot, so a delayed reconciler cannot permit a late bid. It does not then apply that request to the next lot.
9. At suspension, store `GREATEST(0, floor(extract(epoch FROM (deadline_at - clock_timestamp())) * 1000))` as integer milliseconds. At resume, calculate a new `deadline_at` from current PostgreSQL time plus that remainder. An already-due lot is settled before suspension.
10. Successful idempotency records and mutation results commit atomically with the mutation. Concurrent uses of one key serialize on its unique key. Same key/same canonical request replays the original status/body with no repeated state change; same key/different request returns `IDEMPOTENCY_KEY_REUSED`. Keys are scoped by room, actor, and operation. Reads have no idempotency record.
11. A service restart needs no in-memory state: auction rows, deadlines, action history, pool order, ledger, and rosters are durable. Startup reconciliation processes overdue lots and repairs `awaiting_players`/room-closed states exactly once.

## 12. Acceptance and test requirements

### Unit

- First/opening bid, later +5 minimum, presets, custom multiples of five, maximum affordability, and the 1,000-credit boundary.
- PASS/no timer reset/current leader restriction/re-entry only after another bidder’s valid bid.
- Valuation pool membership from the pinned snapshot; valued base bid and insufficient-data floor.
- Three attempts maximum, separate retry rounds, deterministic persisted queue order, and all session/lot transitions.
- Revision increments once per mutation transaction; action IDs/sequences unique for compound changes.

### PostgreSQL integration

- Correct active valuation/dataset pinning; foreign-key retention; all snapshot rows selected without a new eligibility status filter.
- Eight participant maximum inherited from the locked room roster; human/AI identity preserved; every participant receives exactly one 1,000-credit grant.
- Room/host authorization, bearer resolution, valid presence lease, AI rejection, disconnected bidding denial, and multiple valid sessions.
- Budget reservation transfer, purchase settlement, roster uniqueness/ten-item cap, unsold/void no-debit, and incomplete draft preservation.
- PASS and bid action history, idempotent replay across independent sessions, and idempotency-key payload mismatch.
- Expired bid settles and commits before returning `LOT_EXPIRED`; no bid crosses to the next lot.
- All-human disconnect, remaining-time preservation, reconnect resume, permanent-leader departure, `awaiting_ai`, room closure, and pool exhaustion.
- Notification only after commit, none after rollback, cross-instance forwarding, duplicates/out-of-order notifications, and history recovery after a gap.

### Concurrency and recovery

- Simultaneous bids, start requests, PASS/bid races, player-departure/bid races, reconnect/bid races, and multiple expiry workers.
- Verify exactly one accepted transition per expected revision, no double spending, no duplicated Pokémon, and no repeated timer reset on replay.
- Kill/restart a worker before and after commit; recover overdue lots and repair state from PostgreSQL without duplicate awards.
- Verify all auction events, snapshots, action-history responses, and logs contain no credentials, reconnect hashes, tickets, ticket hashes, or authorization headers.

## 13. Scope boundaries

- No bid strategy or automated AI action; AI records and budgets exist only to support the approved `awaiting_ai` handoff.
- No auction timers, bidding, valuation recalculation, roster settlement, or host controls are added to Feature 4.
- No change to room initialization, player IDs, credential formats, presence semantics, room revisions, or `room.*` event payloads.
- No Redis, external broker, durable event-broker service, or client-authoritative auction state.
- No full auction frontend. Any implementation frontend work is limited to types/client/socket revision handling needed to consume the contract.
