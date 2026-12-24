# Feature 6 — AI Bidding Engine: Requirements and Architecture Specification

**Status:** Phase 0 draft — pending requirements approval
**Depends on:** Features 1–5
**Implementation gate:** No application, migration, configuration, or test changes until this specification is approved.

## 1. Purpose

Feature 6 adds server-controlled AI bidders to the existing Feature 5 auction. AI participants use the same lots, queue, opening bids, timer, bid validation, PASS rules, settlement, budgets, roster constraints, revisions, and recovery as human participants. The AI is a decision maker only; it is not a second auction engine.

PostgreSQL remains authoritative. AI decisions are proposals based on a server-loaded auction context. Only the transactional auction service may accept bids or PASS, change auction state, award lots, debit credits, or update rosters.

## 2. Verified implementation baseline

This specification was grounded in the implementation, not just the preceding feature documents.

### 2.1 Valuation and Pokémon data

- `backend/app/services/valuation.py` creates versioned Feature 3 snapshots from one active dataset and the eligibility cohort for the requested ruleset. It stores a formula version, configuration, raw metrics, normalized metrics, and resulting base bids.
- `backend/app/models/valuation.py` binds each valuation row to its valuation version, dataset version, and form-level `pokemon_id`. Valuation rows are scoped by the immutable version rather than the current active version.
- `backend/app/services/auction_valuation.py` builds the Feature 5 pool from the pinned valuation cohort. `AuctionPoolItem` stores the valuation status, source base bid, and opening bid; `insufficient_data` maps to the 10-credit opening floor.
- `backend/app/models/pokemon_data.py` contains dataset-versioned Pokémon forms, six base stats, Pokémon types, a type matchup matrix, form/mega links, ability metadata, and Champions move metadata. The current-lot client snapshot exposes only the form ID and display name; it does not expose those evaluation features or the remaining pool.

### 2.2 Rooms and participant identity

- `backend/app/models/room.py` represents human and AI players with stable room-player IDs and locked roster slots. Room creation seeds AI seats; the connected host may manage AI seats only in the lobby. AI room players have no reconnect credential.
- `backend/app/services/room.py` allocates AI seats, assigns their identity and join order, locks the roster on initialization, and uses PostgreSQL transactions for room mutations. An AI room player currently has room presence `connected`, but does not have a WebSocket presence lease.
- `backend/app/schemas/room.py` and `backend/app/api/room.py` currently accept an optional AI display name but no strategy selection.
- Human WebSocket presence is backed by `RoomPresenceSession` leases and PostgreSQL time. AI must not be treated as a human socket or be granted a reconnect credential.

### 2.3 Auction domain and service

- `backend/app/domain/auction.py` defines the approved 1,000-credit budget, 10-Pokémon roster, 5-credit increment, 60-second lot, 10–150 opening-bid range, PASS/re-entry behavior, state transitions, and deterministic domain validations. It currently rejects AI bids and PASS with `AI_CANNOT_BID`.
- `backend/app/services/auction.py` locks room state before auction state, verifies human identity and presence for REST commands, validates expected auction revision and current lot, then writes bid/PASS action history and notifications in the same PostgreSQL transaction. Settlement, ledger debits, roster allocation, and lot advancement are also transactional.
- `auction_participants` already snapshots each room participant, starting budget, spending, roster count, and participation status. Its database constraints enforce the starting budget and 10-player roster bound.
- `backend/app/services/auction_reconciliation.py` runs a bounded PostgreSQL polling/recovery worker from the FastAPI lifespan. Expiry settlement currently requires a running auction and at least one connected eligible human.
- The current state machine may enter `awaiting_ai` after eligible human rosters are complete and AI seats remain. It does not currently have a transition from `awaiting_ai` back to a running AI phase.
- `backend/app/services/room_notifications.py` forwards committed auction actions over the existing authenticated room WebSocket using separate room and auction revisions. Accepted AI bids/PASS can use the existing action event types; private strategy scores must not be broadcast.
- `backend/app/api/auction.py` exposes only credential-authenticated human auction routes. It requires idempotency keys for mutations and does not provide an AI command endpoint.

### 2.4 AI dependencies and tests

No AI strategy, model integration, or AI bidding module exists in `backend/app`. `backend/pyproject.toml` has no machine-learning, LLM, or model-serving dependency. Existing tests cover AI room-seat creation and Feature 5's rejection of AI bids/PASS; there are no AI strategy, orchestration, or AI completion tests.

## 3. Scope and exclusions

### Included

- Deterministic Pokémon evaluation based on the pinned auction data and each participant's current roster.
- Conservative, aggressive, balanced, and adaptive bidding strategies with meaningfully different rules.
- Hard AI-side budget and roster-completion safeguards.
- A trusted internal integration with the existing transactional auction service.
- Multi-instance-safe AI decision orchestration, deduplication, retries, and recovery.
- AI decision audit records and actionable operational logging.
- Minimal lobby strategy selection and participant/snapshot contract additions if the recommendations in this draft are approved.
- AI bidding during mixed human/AI auctions and completion of AI rosters after the human phase.

### Excluded

- A separate auction, queue, timer, settlement, budget, or roster system.
- Client-side AI decisions or a public AI command API.
- LLM calls, remote inference, model training, machine-learning dependencies, or unversioned randomness.
- Changing any frozen human auction rules or allowing host intervention after the auction starts.
- Replacing or reconnecting AI room members after initialization.
- Promising a completed roster when the remaining pool, available budget, legal bids, or other participants make completion impossible.
- Revealing future queue order or private decision features to room clients.

## 4. Frozen rules and authority

The following Feature 5 rules remain authoritative for humans and AI:

- Each participant starts with 1,000 credits and may own at most 10 Pokémon.
- Pokémon identity and uniqueness remain form-level `pokemon_id`.
- The first bid is at least the lot opening bid; subsequent bids are at least 5 credits above the current high bid.
- Bid amounts are positive integer multiples of 5 and cannot exceed available credits.
- The current leader cannot bid against their own bid or PASS.
- PASS applies until another participant submits a valid bid; PASS does not reset the deadline.
- Accepted bids extend the lot deadline to PostgreSQL time plus 60 seconds.
- Awards, spending, ledger entries, rosters, action history, auction revisions, and notifications are committed atomically by the existing auction service.
- AI commands include the expected auction revision and current lot ID. A stale proposal is rejected and must be reconsidered from an authoritative snapshot.
- AI must not edit database auction rows directly, declare a winner, settle a lot, change the deadline, or bypass domain validation.
- Human presence and human disconnection behavior remain governed by Feature 4 leases and the approved Feature 5 suspension rules.

AI may choose its own bid ceiling and preserve an additional completion reserve. Those strategic limits may be stricter than the server's hard budget validation, never looser.

## 5. Functional requirements

### 5.1 AI participant configuration

- **FR-1:** Every AI participant admitted to an initialized room remains the same locked room player and auction participant created by Features 4 and 5.
- **FR-2:** AI participants receive no reconnect credential and have no human WebSocket presence session.
- **FR-3:** The recommended lobby contract adds an optional `strategy_id` to the host-only AI-seat creation request. Supported identifiers are `conservative`, `balanced`, `aggressive`, and `adaptive`; omission selects `balanced`.
- **FR-4:** The chosen strategy is immutable after room initialization and is copied into the auction participant snapshot. Existing AI seats are migrated to `balanced`; human participants have no AI strategy.
- **FR-5:** Strategy selection changes no room permissions, roster locking, participant identity, or host-transfer rules.

### 5.2 Pokémon evaluation and decision quality

- **FR-6:** For each eligible AI participant, evaluate the current lot's market signal, roster fit, remaining slots, available credits, current bid, and remaining available pool.
- **FR-7:** Use only the auction's pinned `dataset_version_id` and `valuation_version_id`. Never silently switch to the current active dataset or a different valuation version.
- **FR-8:** Use actual dataset fields only: pinned `opening_bid`/valuation status and, where needed, dataset-versioned Pokémon types, `TypeMatchup`, and the six stored base stats. Features absent from a row are unavailable, not inferred as facts.
- **FR-9:** The first scoring version may use types and base stats for transparent roster-coverage heuristics. It must not claim unrepresented role labels or battle outcomes. Ability/move effects are excluded from the initial strategy unless their semantics and completeness are separately validated.
- **FR-10:** Evaluation must account for marginal utility to the existing roster; duplicate type coverage has diminishing value. It must not prohibit different forms of the same species because Feature 5 uniqueness is form-level.
- **FR-11:** The AI's evaluation context may include current public participant/roster state and unordered remaining-pool attributes, but must not contain future queue positions or private human data.
- **FR-12:** For the same normalized input, strategy ID, and strategy version, the decision is reproducible. Tie-breaking is deterministic.

### 5.3 Budget and roster completion

- **FR-13:** Budget input is derived from the server snapshot: `available_credits` is the authoritative spendable amount after settled spending and any current reservation.
- **FR-14:** An AI must never propose a bid below `minimum_next_bid`, above `available_credits`, outside the 5-credit increment, or above its strategic maximum.
- **FR-15:** Calculate a completion reserve for remaining roster slots using the lowest opening bids among distinct still-available pool items, bounded by the number of remaining slots. The 10-credit opening floor is the minimum fallback when no more precise future-pool minimum is available.
- **FR-16:** When evaluating a possible win on the current lot, reserve enough credits for the remaining slots *after* that purchase. If the pool contains fewer remaining distinct forms than slots, mark full completion as infeasible and continue best-effort drafting without claiming a guarantee.
- **FR-17:** If no legal bid remains below the strategy's cap and completion reserve, the strategy may PASS or return `NO_ACTION`; it must not intentionally spend the protected completion reserve.
- **FR-18:** When the remaining pool is scarce relative to an AI's open roster slots, the adaptive and balanced strategies prioritize completion feasibility over marginal optimization, subject to the hard budget and legal bid constraints.
- **FR-19:** “Complete the roster whenever conditions permit” means the engine continues taking legal, budget-safe opportunities while enough distinct pool items and sufficient credits remain. It is not a guarantee against human outbids, exhausted attempts, disconnection rules, or an infeasible pool.

### 5.4 Proposed actions

- **FR-20:** The pure decision engine returns exactly one proposal: `BID(amount)`, `PASS`, or `NO_ACTION`, plus strategy/version, bounded input summary, and a concise reason code/explanation.
- **FR-21:** `PASS` is used when the strategy intentionally withdraws from the current lot and should remain out until another valid bid. `NO_ACTION` does not mutate auction state and is used when the AI is ineligible, the lot is not actionable, or the strategy has no useful action.
- **FR-22:** Every `BID` and `PASS` proposal goes through a private, trusted internal command on `AuctionService`. There is no public HTTP endpoint that accepts an AI participant ID or proposal.
- **FR-23:** The internal service reloads and locks authoritative room, auction, lot, and participant rows; validates AI kind, locked membership, eligibility, phase, current revision, lot, PASS state, and budget; then delegates to the same domain rules and transactional state changes as a human action.
- **FR-24:** The internal command records the AI participant as the actor. A strategy engine cannot grant itself actor identity or invoke a host-only command.
- **FR-25:** The command is idempotent and safe under duplicate delivery. A rejected stale decision is marked stale and may be recalculated only from a new authoritative revision.

## 6. Evaluation and budget methodology

### 6.1 Evaluation inputs

The coordinator builds a narrow internal context from the current database state:

1. Auction/room IDs, status, execution phase, auction revision, and current lot ID.
2. The AI participant's strategy snapshot, roster, roster count, spent credits, available credits, and participation state.
3. Current lot `opening_bid`, `current_high_bid`, `minimum_next_bid`, leader, attempt, and deadline-derived eligibility.
4. The pinned valuation source status/base bid, with `insufficient_data` explicitly identified.
5. Dataset-versioned type and six-stat facts for the current form and current roster; matchup data may inform type coverage.
6. An unordered list or aggregate of still-available distinct forms and their opening bids/types/stats for feasibility and scarcity calculations.
7. Other participants' public roster, presence, and relevant budget snapshots only where needed for the strategy; do not include reconnect credentials, hashes, session IDs, or unnecessary personal data.

The existing REST/WebSocket snapshot is insufficient for all of this: it has participant budgets/rosters and the current lot but does not carry the full pool or Pokémon stats/types. The AI context is an internal server-side projection, not a new public snapshot of hidden queue order.

### 6.2 Recommended scoring model

Use deterministic heuristic scoring, not a trained model:

- **Market signal:** pinned opening bid and valuation status. A valued opening bid is a Feature 3 market-derived anchor; an `insufficient_data` item remains an explicit low-confidence/floor case.
- **Marginal roster fit:** incremental type coverage and complementary observed stat profile relative to this AI's own roster. Type coverage can use the pinned dataset's type and matchup tables. Stat features are normalized within the pinned eligible pool.
- **Scarcity/completion pressure:** compare this AI's remaining slots with the number and minimum opening cost of remaining distinct forms.
- **Cost pressure:** compare the current legal bid and prospective bid with available credits after the completion reserve.
- **Tie-break:** stable `pokemon_id`/strategy rule ordering; never randomize decision output.

Keep the scorer pure and separate from I/O. Store feature names, normalized scores, reserve, cap, and selected reason code in a bounded summary. Exact weights/thresholds are intentionally left for approval and simulation in Phase 1 of implementation; they are not facts in the present dataset or frozen Feature 5 rules.

### 6.3 Hard reserve

For an AI with `r` slots remaining, compute the minimum future acquisition cost from the lowest opening bids of the distinct items that remain available, capped at `r`. For a prospective current-lot win, compute the future reserve for `max(0, r - 1)` slots. The permitted AI bid is bounded by:

`min(server_available_credits, server_available_credits - future_completion_reserve, strategy_value_cap)`

The implementation must treat a negative or inconsistent cap as “no legal strategic bid,” not as a value to clamp into a success. The existing Feature 5 service still performs final budget validation and rejects an over-budget action.

## 7. Strategy definitions

All strategies use the same context, domain rules, and hard completion/budget guard. They differ in thresholds, value-versus-cost tradeoffs, and scarcity response—not random multipliers.

| Strategy | Distinct behavior |
|---|---|
| `conservative` | Requires a stronger marginal roster-fit/value signal, bids close to the legal minimum, preserves the largest discretionary reserve, and withdraws early when expected price exceeds its value cap. |
| `aggressive` | Targets its highest marginal-fit candidates and continues competing up to a higher value-derived cap, while still respecting the hard reserve and legal budget. It does not blindly bid on every lot. |
| `balanced` | Default. Combines market signal, marginal roster fit, and cost efficiency; it generally starts at the legal minimum and raises only when the fit remains worth the price and reserve. |
| `adaptive` | Adjusts its value cap and reserve pressure using current roster deficit, available-pool-to-slots ratio, remaining budget slack, retry round, and observed bidding. It remains deterministic for an identical context and versioned configuration. |

The final numeric thresholds and scoring weights must be versioned and validated against fixed scenario fixtures and repeatable auction simulations. Do not describe the strategies as calibrated or balanced until that validation has been reviewed.

## 8. AI lifecycle and auction state model

### 8.1 AI decision lifecycle

`eligible → context_loaded → decision_claimed → proposed → executed | no_action | stale | rejected | retryable_failure`

- A context is actionable only for an active AI auction participant, an open current lot, and an allowed auction phase.
- A decision is uniquely associated with its auction, AI participant, lot, and input auction revision.
- `BID`/`PASS` execution is performed by the auction service; `NO_ACTION` writes only an AI decision record.
- A crashed claim expires using PostgreSQL time and can be reclaimed. A completed/no-action decision for the same input revision cannot be repeated.
- New decisions are triggered by committed lot-open, valid bid/PASS, relevant presence/status, and recovery observations—not by a tight strategy loop.

### 8.2 Auction phase and existing status compatibility

Feature 5 currently has statuses `ready`, `running`, `awaiting_players`, `awaiting_ai`, `completed`, and `incomplete`. `awaiting_ai` is presently a handoff state and the status machine does not permit it to resume for AI activity. Moreover, the timer worker currently requires a connected human. Those rules must be extended; otherwise AI-only completion cannot work.

Recommended additive model:

- Add `execution_phase = human | ai` to the auction session and snapshot. New auctions start in `human`.
- While `execution_phase=human`, eligible AI may bid alongside eligible humans while auction status is `running`. If all eligible humans disconnect while a human roster remains incomplete, the existing `awaiting_players` suspension still wins and AI decisions stop.
- When all eligible human rosters are complete and incomplete AI seats plus available pool remain, retain the established `awaiting_ai` handoff. The coordinator atomically changes to `execution_phase=ai`, returns status to `running`, opens the next lot, and starts its normal PostgreSQL 60-second deadline.
- In `execution_phase=ai`, after each awarded, unsold, or voided lot, continue directly to the next eligible pool item while an AI roster remains incomplete. Do not send the auction back to `awaiting_ai` after every AI lot; `awaiting_ai` is the one-time handoff into AI execution.
- During `execution_phase=ai`, completion does not require a connected human lease; eligible AI may progress while all humans are complete or disconnected. Room host presence/transfer does not authorize or disable auction decisions.
- Feature 4 room-presence callbacks must preserve this phase rule: a host change or human disconnect during `execution_phase=ai` does not suspend an otherwise active AI auction. Existing human-phase suspension behavior remains unchanged.
- When all required human and AI rosters are complete, transition to `completed`. If the available pool/attempts are exhausted first, transition to `incomplete` and preserve settled results.
- If human rosters are incomplete and no human is connected, keep Feature 5's `awaiting_players` semantics. Do not use AI to override that human-presence rule.
- AI room presence remains distinct from worker health. The existing AI room-player row's `connected` presence is not proof that an AI decision worker is alive.

The `execution_phase` proposal avoids conflating an AI-only running auction with human-presence eligibility. It requires updating the state transition validator, database check constraints, service guards, recovery worker, snapshot schema, and status audit actions in one Feature 6 migration/release.

## 9. Orchestration and multi-instance safety

- Add a bounded AI decision coordinator to the existing FastAPI background-worker lifecycle. Reuse PostgreSQL, the existing auction worker settings/polling pattern, and committed auction notifications as wake-up hints; retain database scans for startup/recovery correctness.
- A PostgreSQL notification is not a durable job. Every worker must be able to rediscover actionable auction state from persisted rows after notification loss or process restart.
- Use a unique decision key plus a PostgreSQL claim/lease (or equivalent transactional row claim) to prevent two backend instances from executing the same participant/lot/revision decision. Do not rely on `asyncio.Lock` or process-local memory.
- Keep row locks in the established order: room → auction → lot → participants → AI decision. Do not hold a database transaction or lock while performing expensive scoring or waiting on external services.
- Decision calculation is local, deterministic, and bounded. The proposed p95 target is under one second from a committed trigger to a proposal; exact operational SLO is an open approval item.
- Process multiple AI participants in a stable, documented order or stable rotation. Concurrent human/AI requests serialize through PostgreSQL. The loser of a revision race is stale and must re-read state; it must never commit a decision from an old snapshot.
- Do not allow repeated AI bids to keep extending a lot without reconsideration: one decision per participant/lot/revision, respect current-leader and PASS rules, and re-evaluate only after a new committed auction revision.
- Transient database failures use the existing bounded database retry policy. Scoring/data validation failures create an explicit failed decision record and a safe operational error; they do not silently become a bid.
- In the AI phase, an unresponsive strategy does not pause or extend a deadline. The existing deadline worker remains authoritative; a lot may become unsold and the auction may become incomplete if recovery/available pool is exhausted.

## 10. Feature 5 integration contract

### Input to the decision engine

An immutable, typed, internal context containing only the facts in §6.1, including `auction_revision` and `lot_id`. It has no database session, mutable ORM objects, reconnect credentials, room permissions, or future queue positions.

### Decision output

`BID(amount)`, `PASS`, or `NO_ACTION`, paired with:

- input auction revision and lot ID;
- strategy ID and strategy/config version;
- deterministic reason code and short explanation;
- bounded feature-score/reserve summary.

### Transactional command

The worker calls a non-HTTP `AuctionService` command with the decision reference and expected revision. Within the transaction, the service re-locks and revalidates the room, auction, participant kind/eligibility, phase, open lot, presence/roster state, minimum bid, budget, and PASS sequence. It then uses the existing action/ledger/roster/notification path.

The public human REST routes remain credential-authenticated and cannot accept AI player IDs. A client cannot impersonate an AI, submit its decision, or set a strategy after roster lock.

### Events and snapshots

- Accepted AI bids and PASS actions reuse the existing committed `auction.bid_accepted` and `auction.participant_passed` actions, with the AI participant ID as actor.
- Extend the authoritative snapshot with execution phase and the snapshotted strategy identifier if approved.
- Keep room and auction revisions separate. Preserve existing event envelope and PostgreSQL post-commit delivery/recovery.
- Do not publish `NO_ACTION`, private feature scores, reserve calculations, rationale, or decision-table contents to room broadcasts. The UI can display the AI participant type and its accepted public actions.

## 11. Persistence proposal

Add a Feature 6 Alembic migration; do not edit prior migrations.

1. **Room AI strategy:** add a constrained nullable `ai_strategy` to `room_players`; human rows must be null and AI rows must have one supported strategy. Backfill existing AI seats to `balanced`. Extend `AddAiPlayerRequest` and `RoomPlayerOut` additively.
2. **Auction snapshot:** add nullable `ai_strategy_snapshot` to `auction_participants` (null for humans), populated at auction creation, so the selected strategy is immutable and auditable for that auction.
3. **Execution phase:** add `execution_phase` to `auction_sessions`, default `human`, constrained to `human|ai`; migrate state checks without weakening existing auction status, timestamp, or one-open-lot constraints.
4. **AI decision audit/claim table:** add `ai_decisions` with at minimum:
   - UUID decision ID; auction, participant, and lot foreign keys;
   - strategy ID/version and input auction revision;
   - proposed action and nullable proposed bid amount;
   - bounded JSONB feature/input summary and short reason code/text;
   - state (`claimed`, `executed`, `no_action`, `stale`, `rejected`, `retryable_failure`);
   - PostgreSQL created/updated/claim-expiry timestamps;
   - execution result code and resulting `AuctionAction.event_id` when applicable.
   - Unique `(auction_id, participant_id, lot_id, input_auction_revision)` for duplicate-decision prevention; indexes for claim expiry and auction/participant history.
   - Database checks for action values, valid strategy IDs, bounded reason/summary size where practical, and bid multiples/amount shape.

The table is operational audit state, not an alternate bid/settlement ledger. Accepted actions remain in `auction_actions`/`auction_bids`; spending and ownership remain exclusively in the current Feature 5 ledger and roster tables. Retention should follow the auction history policy and must not remove decision records while the auction is active.

## 12. API and internal service changes

- Extend the existing host-only `POST /api/rooms/{room_code}/players/ai` request with optional strategy selection. Default is `balanced`; only lobby state accepts it.
- Include strategy ID in room snapshots for lobby visibility and immutable auction participant snapshot for the auction.
- Extend `AuctionSnapshotOut` with `execution_phase` and, if desired, strategy IDs. Do not return decision rationale or raw scores in public snapshots.
- Add internal domain/context types, evaluator/strategy registry, AI decision coordinator, and `AuctionService` internal command. Exact module names are implementation choices.
- No AI REST route, AI reconnect token, browser model integration, new broker, external model service, or new Python runtime dependency is proposed.

## 13. Explainability and auditability

Each decision record includes auction ID, AI participant ID, lot ID, input revision, strategy and version, decision timestamp, proposed action/amount, a bounded summary of the relevant inputs and derived scores, a concise reason, and final execution result/action reference.

Store enough to reproduce the decision without copying entire database snapshots. Do not store credentials, credential hashes, presence-session identifiers, human-authentication data, or unnecessary personal data. User-facing room broadcasts expose only the accepted action and existing public auction snapshot, not internal strategy reasoning.

Operational logs should identify auction, AI participant, lot, strategy, revision, and stable error/result codes. Never log credentials, hashes, raw authorization headers, or the full internal evaluation context.

## 14. Error handling and recovery

- **Stale revision/current lot:** mark decision stale, fetch fresh state, and wait for/re-process the new revision. Do not retry the same proposal against changed state.
- **Duplicate claim/action:** unique constraints and the existing auction idempotency/action uniqueness return the prior result or mark the duplicate as already processed.
- **Database transient failure:** bounded retry after transaction rollback; claims expire using PostgreSQL time.
- **Permanent invalid data/strategy result:** record a rejected/failed result and emit sanitized error logs; do not substitute a success-shaped bid.
- **Worker crash/restart:** expired claims are reclaimed; startup scanning rediscovers running AI-enabled auctions and the `awaiting_ai` handoff.
- **Feature 4 disconnection:** AI does not receive a human credential or presence session. In the human phase, existing `awaiting_players` semantics apply if no eligible human remains. In the AI phase, human connectivity is not a prerequisite.
- **Strategy failure near deadline:** no timer reset; normal settlement/recovery proceeds. The system reports an explicit operational error and may end `incomplete` if the pool becomes unavailable.
- **Invalid AI action:** reject through the same authoritative validation path; do not directly repair or alter the auction from the AI engine.

## 15. Non-functional requirements

- **Authority:** PostgreSQL and the transactional auction service remain the sole source of truth.
- **Concurrency:** safe with multiple FastAPI instances, concurrent humans, multiple AI workers, notification loss, and process restarts.
- **Latency:** local deterministic strategy processing must fit comfortably in a 60-second lot; proposed target is p95 under one second per decision.
- **Reproducibility:** fixed context + strategy/config version yields identical output.
- **Availability:** AI failure cannot corrupt auction state or prevent humans from acting while the human phase is otherwise running.
- **Privacy/security:** no new AI credentials, public identity claims, external data transfer, or sensitive logging.
- **Dependencies:** reuse FastAPI, async SQLAlchemy, PostgreSQL, current worker/listener lifecycle, and existing tests. No broker or heavyweight model dependency.
- **Compatibility:** existing human API contracts, room identity, Feature 4 presence, Feature 5 human rules, revisions, event envelope, and ledger invariants remain compatible.

## 16. Testable acceptance criteria

- [ ] Four strategy implementations produce meaningfully different, deterministic decisions for reviewed fixed scenarios; changing only randomness is not an acceptable distinction.
- [ ] Evaluation uses only the pinned dataset/valuation versions and actual data fields; missing stats/types do not become invented facts.
- [ ] A scorer's type-coverage and stat-complement decisions are reproducible and never treat different forms as the same auction item.
- [ ] AI decisions account for roster count, actual available credits, minimum next bid, and completion reserve; no proposal violates amount granularity or hard budget.
- [ ] Scenarios with enough distinct pool, adequate budget, no competing bids, and operational AI workers complete AI rosters to ten; infeasible pool/budget cases are reported as infeasible rather than falsely guaranteed.
- [ ] AI participates on an open lot alongside humans when the approved phase policy allows; accepted AI bids/PASS use normal Feature 5 action records, revisions, deadlines, idempotency, and settlement.
- [ ] Human REST endpoints cannot impersonate an AI. AI has no reconnect credential, and internal commands reject human IDs or unlocked/departed AI seats.
- [ ] A stale proposal, wrong lot, PASS restriction, full roster, disconnected/ineligible participant, unsupported phase, or insufficient budget is rejected without partial mutation.
- [ ] Concurrent workers do not execute the same AI participant/lot/revision decision twice. Concurrent human/AI commands preserve room-first lock order and never accept a stale bid.
- [ ] `awaiting_ai` can recover into an AI execution phase after restart; AI-only progression does not require a connected human, but incomplete human rosters still respect `awaiting_players`.
- [ ] Worker crash, expired decision claim, transient database failure, strategy exception, and notification loss are covered without duplicate bids, duplicate settlement, or corrupted ledger/roster state.
- [ ] AI internal decisions are persisted with bounded explainability data and execution outcomes; credentials, hashes, raw private context, and rationale are absent from broadcasts/logs.
- [ ] Existing Feature 1–5 unit and PostgreSQL integration tests continue to pass; add cross-instance AI concurrency, migration, lifecycle, service, worker, and WebSocket tests.
- [ ] The Feature 6 release gate includes backend tests, migration checks, WebSocket verification, deterministic simulation fixtures, and a complete mixed human/AI auction flow. No scenario is reported as passed unless executed.

## 17. Risks and unresolved decisions

The following are recommendations requiring confirmation or calibration before implementation:

1. **Mixed bidding policy:** recommend AI may bid alongside humans from the first running lot, then continue in an AI-only phase after humans complete. This best satisfies the objective to compete with humans and complete AI rosters, but Feature 5 currently rejects AI bids.
2. **AI-only state representation:** recommend adding `execution_phase` rather than a new public auction status. Confirm this is preferred over a dedicated `running_ai` status before database/API migration.
3. **Strategy selection:** recommend host selection when adding an AI seat, with `balanced` default and the other three strategies available. Confirm whether styles should be host-selectable or only selected by server configuration.
4. **Scoring calibration:** exact feature weights, value caps, adaptive scarcity thresholds, and aggression levels need review against pinned data and simulation results. No game-performance labels or approved numerical weights currently exist.
5. **Completion definition:** confirm the operational interpretation of “whenever conditions permit.” The recommended definition excludes lots another participant can legally outbid or a pool/budget that cannot fill the remaining slots.
6. **Decision scheduling:** confirm whether AI seats are processed in stable join order or stable rotation. Either must be persisted/documented and avoid an arbitrary first-seat advantage.
7. **Latency SLO:** proposed p95 under one second; approve or replace it after measurements on the expected database/runtime.
8. **Audit retention:** retain AI decision records with auction history while active; the repository has no approved general retention duration for completed auctions.
9. **Move/ability evaluation:** dataset fields exist, but no approved semantic model connects them to roster value. Keep them out of the first evaluator unless separately validated.
10. **Failure policy:** recommended behavior is no timer pause or extension for AI failure and normal settlement/recovery. Confirm whether repeated AI failures should produce a distinct operator-visible incomplete reason.

## 18. Source files inspected

Backend implementation: `backend/app/services/valuation.py`, `backend/app/models/valuation.py`, `backend/app/models/pokemon_data.py`, `backend/app/services/auction_valuation.py`, `backend/app/domain/auction.py`, `backend/app/models/room.py`, `backend/app/services/room.py`, `backend/app/schemas/room.py`, `backend/app/api/room.py`, `backend/app/models/auction.py`, `backend/app/schemas/auction.py`, `backend/app/services/auction.py`, `backend/app/api/auction.py`, `backend/app/services/auction_reconciliation.py`, `backend/app/services/room_notifications.py`, `backend/app/core/config.py`, `backend/app/main.py`, and `backend/pyproject.toml`.

Tests and prior contracts: `backend/tests/unit/test_auction_unit.py`, `backend/tests/unit/test_room_unit.py`, `backend/tests/integration/test_auction_api_integration.py`, `docs/specs/feature-3/spec.md`, `docs/specs/feature-4/spec.md`, `docs/specs/feature-5/spec.md`, and `docs/plans/feature-5/plan.md`.
