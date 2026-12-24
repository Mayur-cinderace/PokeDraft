# Feature 6 — AI Bidding Engine: Proposed Implementation Plan

**Status:** Phase 0 planning deliverable — pending approval
**Specification:** [spec.md](../../specs/feature-6/spec.md)
**Base:** Feature 5 auction core and `0005_feature_5_auction_core`
**Gate:** Do not start implementation until the Feature 6 specification and unresolved policy decisions are approved.

## 1. Architecture decision

Implement a deterministic, rule-based heuristic engine behind a narrow AI decision interface. Keep Pokémon evaluation, strategy choice, and budget planning pure and separately testable. Keep every accepted bid/PASS, deadline, settlement, ledger, roster, revision, and event in the existing transactional `AuctionService`.

Use PostgreSQL decision records and claims to coordinate multiple backend instances. Run orchestration within the existing FastAPI worker lifecycle and use existing auction notifications only as wake-up hints; durable state scans provide recovery. Do not add Redis, Kafka, an external scheduler, an LLM, or an ML runtime.

Default new AI seats to `balanced`. Support per-seat `conservative`, `aggressive`, `balanced`, and `adaptive` strategies through the lobby's existing host-controlled AI-seat creation path. Exact scoring weights remain a decision gate before Phase 1.

## 2. Alternatives considered

| Alternative | Decision |
|---|---|
| Deterministic scoring and explicit rule strategies | Recommended: low latency, reproducible tests, inspectable reasons, no data export, and no new dependencies. |
| One fixed bid script | Rejected: does not adapt to roster needs, affordability, scarcity, or different strategy personalities. |
| Lightweight ML model | Defer: no training dataset, model serving/runtime, evaluation baseline, version lifecycle, or hardware requirement currently exists. A trained model could be considered only after simulation data and a measurable improvement case. |
| LLM planning | Rejected for the initial feature: unnecessary external/data dependency, variable latency, nondeterministic output, cost, prompt-security exposure, and difficulty proving every proposal satisfies the 60-second and budget constraints. |
| Independent AI auction engine | Rejected: would duplicate state, locks, timers, event history, budget settlement, and recovery and would violate Feature 5 authority. |

## 3. Phases and dependencies

### Phase 0 — Requirements and architecture — current

- Deliver `docs/specs/feature-6/spec.md` and this plan.
- Record implementation facts, state-machine gaps, integration boundaries, recommendations, and unresolved decisions.
- No code, migration, configuration, or test changes.
- **Exit:** requirements, phase semantics, strategy selection, completion definition, and numeric calibration gates reviewed and approved.

### Phase 1 — Pure decision contracts and deterministic strategies

- Define immutable `AiDecisionContext`, dataset/roster feature values, `AiProposedAction`, reason codes, strategy ID/version, and strategy registry.
- Implement pinned-data feature extraction for market value, type coverage, base-stat complement, scarcity, and cost.
- Implement all four strategy personalities with explicit distinct rules and a shared completion/budget guard.
- Keep evaluation free of SQLAlchemy sessions, I/O, network calls, randomness, and auction mutations.
- Add fixed-input tests for scoring, ties, missing data, roster fit, budget reserves, legal bid amounts, PASS, no-action, and identical replay behavior.
- **Depends on:** approved Feature 6 context, scoring weights, thresholds, and completion semantics.
- **Exit:** deterministic domain tests pass and strategy behavior is reviewed against fixture scenarios.

### Phase 2 — Strategy snapshot, AI decision audit, and migration

- Add a new Alembic migration; do not modify migrations `0004` or `0005`.
- Add lobby-only AI strategy selection with `balanced` default, persist it on AI room players, and expose it additively in room snapshots.
- Snapshot the AI strategy into `AuctionParticipant` when the auction is created.
- Add `AuctionSession.execution_phase` (`human`/`ai`) and the `ai_decisions` claim/audit table with unique keys, bounded summaries, status constraints, indexes, and PostgreSQL claim timestamps.
- Preserve every existing FK, budget/roster check, auction status check, and one-open-lot constraint; update those constraints only where the new phase requires it.
- Test upgrades/downgrades, default backfill for existing AI seats, invalid strategy constraints, FK scope, unique decision claims, and action-state checks on PostgreSQL.
- **Depends on:** Phase 0 approval.
- **Exit:** schema upgrade is additive, repeatable, constraint-tested, and contains no strategy-specific auction settlement data.

### Phase 3 — Trusted internal command through `AuctionService`

- Add an internal AI command that receives a decision reference, participant ID, lot ID, expected auction revision, proposed action, and optional amount.
- Reuse room-first lock ordering and existing bid/PASS domain rules, idempotency, action rows, revisions, and post-commit notification.
- Authenticate the internal actor from the locked auction/room participant rows; never use a reconnect credential for AI.
- Keep HTTP human endpoints unchanged as an authorization boundary; never add a public AI action route.
- Revalidate room/auction state, AI kind, roster lock, participation status, current lot, expected revision, PASS status, budget reserve, and legal amount under the transaction.
- Record decision outcome/action reference transactionally with the accepted action where possible. Record `NO_ACTION`, stale, and failed outcomes without mutating auction state.
- Add service tests for valid AI bid/PASS, budget and reserve rejection, wrong actor kind, departed/unlocked AI, stale revisions, duplicate decision, full roster, wrong lot, pass re-entry, and rollback.
- **Depends on:** Phases 1 and 2.
- **Exit:** AI cannot write auction tables except through the service; all mutations remain atomic and existing human tests remain unchanged.

### Phase 4 — Lifecycle, coordinator, multi-instance claims, and recovery

- Extend the auction state machine and persistence checks for `execution_phase`.
- Permit AI participation in the mixed human phase while preserving `awaiting_players` when human rosters remain incomplete and no human lease is active.
- Implement the `awaiting_ai` handoff to `running`/AI phase, open a normal lot, and continue the existing timer/settlement loop without requiring a human connection in AI phase.
- In AI phase, advance directly from each resolved lot to the next eligible lot until AI rosters complete or the pool is exhausted; do not re-enter the `awaiting_ai` handoff after each lot. Ignore human-presence-only room changes for AI-phase suspension.
- Add a bounded AI coordinator to the existing worker lifecycle. Discover work from PostgreSQL state after startup and periodically; use notifications as non-authoritative wake-ups.
- Claim each `(auction, AI participant, lot, input revision)` once using PostgreSQL uniqueness and leases. Re-check the context after claims and before service execution.
- Order work by the approved stable scheduling policy; stale decisions are discarded and not replayed against a new revision.
- Recover expired claims and active AI-phase auctions after process restart. Do not pause or extend a lot for an AI worker failure.
- Add integration tests for multiple workers, concurrent human/AI bids, duplicate notifications, worker crashes/expired leases, lost wake-ups, transaction rollback, `awaiting_ai` restart, and connected-human disconnection in both phases.
- **Depends on:** Phases 2 and 3.
- **Exit:** two backend instances cannot duplicate or bypass decisions; restart recovers from PostgreSQL state; all deadlines and awards remain Feature 5-owned.

### Phase 5 — Snapshot, WebSocket, lobby, and frontend visibility

- Add execution phase/strategy IDs to typed snapshots where approved.
- Reuse the current Feature 4 room socket and Feature 5 `auction.snapshot`/`auction.update` protocol. AI bids/PASS appear as normal committed participant actions.
- Do not broadcast private scores, AI feature vectors, or `NO_ACTION`.
- Expose lobby strategy selection through the existing host-only add-AI control; preserve roster-lock and AI seat-removal rules.
- Display AI strategy/participant type and resulting accepted actions without implying that AI has a human presence session.
- Add API, component, WebSocket event, reconnect, revision-gap, and failure-state tests.
- **Depends on:** Phase 2 snapshot contracts and Phase 4 event behavior.
- **Exit:** AI functionality is visible and understandable without revealing internal strategy records or future queue order.

### Phase 6 — Simulation, full integration, and release gate

- Run deterministic strategy fixtures and repeatable mixed human/AI simulations across all strategies, budgets, type coverage, pool sizes, and auction progress.
- Tune/version numeric scoring configuration based on approved success and spend metrics; do not change frozen Feature 5 rules.
- Verify 10-slot completion when feasible, budget reserves, pass/re-entry, human/AI competition, late deadlines, suspension, recovery, idempotency, ledger consistency, and terminal state.
- Run all backend unit and PostgreSQL integration suites, migration verification, concurrent-worker tests, WebSocket tests, frontend Vitest/build, and manual mixed-auction E2E.
- Verify no credentials/hash/private scores are in logs or broadcasts; inspect query bounds and worker latency.
- **Depends on:** Phases 1–5.
- **Exit:** all approved acceptance criteria pass and remaining limitations are documented. Stop at Feature 6; do not begin a later feature.

## 4. Expected change areas

Final file names are implementation choices; likely areas include:

- New pure AI domain/strategy modules under `backend/app/domain/` or `backend/app/services/`.
- New AI context and decision schemas under `backend/app/schemas/`.
- Additive `room_players`, `auction_participants`, `auction_sessions`, and `ai_decisions` model/migration changes.
- A coordinator/worker module and FastAPI lifespan registration.
- Narrow internal command and lifecycle changes in `backend/app/services/auction.py` and its domain transition helpers.
- Additive strategy support in `backend/app/schemas/room.py`, `backend/app/api/room.py`, and `backend/app/services/room.py`.
- Additive snapshot/event types in `backend/app/schemas/auction.py` and the existing room notification path.
- Focused unit, PostgreSQL integration, worker, WebSocket, frontend, and deterministic simulation tests.

Do not create a new WebSocket manager, auction service, public AI mutation API, or external infrastructure.

## 5. Cross-phase safety rules

- Keep all algorithm inputs pinned to the auction snapshot's dataset and valuation versions.
- Never hold database locks while evaluating strategies.
- Use the exact same atomic budget, bid, PASS, settlement, and roster rules for AI and humans.
- Make claims and retries idempotent across processes and restarts.
- Make `NO_ACTION` auditable but not an auction revision/action event.
- Keep strategy version and decision reason internal; broadcasts report only committed public auction state.
- Do not assert roster completion when competition, pool exhaustion, credits, or permanent departure makes it impossible.
- No implementation phase begins until the documented open decisions are approved.
