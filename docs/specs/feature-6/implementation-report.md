# Feature 6: implementation report

## Architecture
* `app/ai/evaluation.py`: pure scoring (stats, market signal, type coverage, overlap, stat synergy).
* `app/ai/strategies.py`: completion reserve and the four strategies.
* `app/ai/coordinator.py`: polls PostgreSQL, builds context, runs one AI action per auction per tick.
* `AuctionService.execute_ai_decision` / `begin_ai_phase`: the only write paths. Human and AI
  bids and PASSes share `_apply_bid` / `_apply_pass`. There is no AI HTTP route.

## Database (`0006_feature_6_ai_bidding`)
`room_players.ai_strategy`, `auction_participants.ai_strategy_snapshot`,
`auction_sessions.execution_phase`, table `ai_decisions`, and a session guard that allows
`awaiting_ai -> running` only in the AI phase.

## Behaviour
* AI bids alongside humans, then finishes alone once human rosters are complete.
* Human disconnection does not suspend the AI-only phase.
* Price cap: `fair_share * (0.4 + 1.6 * priority) * aggression`, bounded by available credits
  minus the reserve (greater of 10 per remaining slot, or the cheapest remaining opening bids).
* Order between AI seats is a per-lot hash rotation.

## Differences from the plan and brief
* No claim/lease columns: decision and action commit in one transaction under the room lock,
  with a unique (auction, participant, lot, revision) key.
* Polling only; auction notifications are not used as wake-ups.
* The auction service enforces Feature 5's 10-credit-per-remaining-slot minimum completion
  reserve for human and AI bids. AI strategies may apply a larger reserve based on the cheapest
  remaining pool items.
* The spec's approval gate was taken as cleared by the request to implement, using its
  recommended options.

## Known limitations
* Strategy weights are uncalibrated first values.
* Abilities and moves are not evaluated.
* A process crash before commit is retried; there is no record of the lost attempt.
* Stale or failed attempts are logged, not stored in `ai_decisions`.
* AI lots last the full 60 seconds after the last bid, so the AI-only phase can take a long
  time in real use (roughly one minute or more per remaining slot).
* Not exercised: a real browser session, a multi-process deployment, injected database outage.
