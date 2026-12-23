# Feature 2 — Pokémon Data Foundation: Specification

**Status:** Revised — Pending Approval  
**Dataset Baseline:** `data/source/pokemon-data/` v1.3.2

---

## 1. Scope & Exclusions

### Included in Feature 2
- Version-isolated, normalized PostgreSQL schema (13 tables) and Alembic migrations for Pokémon reference data, type matchups, Mega Evolutions as separate draftable entries, Champions learnsets (`pokemon_champions_moves`), raw championship results (`championship_results`), competitive eligibility, and competitive statistics with full provenance.
- Idempotent, transactional ingestion pipeline for `pokemon-data` v1.3.2 that preserves historical dataset versions.
- Read-only FastAPI endpoints to list, filter, search, and inspect Pokémon entries, eligibility, and statistics.
- Frontend Pokémon Catalog / Explorer view and detail modal.

### Explicitly Excluded from Feature 2
- Auction mechanics, bidding, timers, or room management.
- AI bidder logic or personalities.
- Valuation formula calculation ($S_p$, percentiles, or base bids).
- Ingestion of `reference/learnsets.json` (all-games mainline learnsets) and `competitive/eligible_items.json` (deferred to future features; retained as immutable source files).

---

## 2. Pokémon Entry Semantics

- **Reference/Catalog Records (`1,579` forms)**: `pokemon_forms` stores all PokéAPI forms in the dataset. Not all `1,579` forms are draftable.
- **Separate Mega Draft Entries**: Mega Evolutions (e.g., `charizard`, `charizard-mega-x`, `charizard-mega-y`) are stored as separate `pokemon_forms` rows linked to their base species via `mega_evolutions.base_pokemon_id`.
- **Ruleset-Eligible Entries (`382` forms)**: `pokemon_eligibility` defines which `pokemon_forms` are eligible for a given ruleset (e.g., `champions-md`) and preserves `confidence` (`confirmed`, `inferred`, `unverified`), `verification`, and `source_url`.

---

## 3. Functional Requirements

- **FR-1 (Version-Isolated Reference & Mega Data)**: All dataset-dependent reference tables (`types`, `type_matchups`, `pokemon_forms`, `pokemon_types`, `abilities`, `pokemon_abilities`, `mega_evolutions`, `moves`, `pokemon_champions_moves`) are scoped by `dataset_version_id`. `dataset_versions` stores `source_checksum` and `manifest` (JSONB), with a database-level partial unique index ensuring at most one active version. Importing a new version never overwrites historical versions.
- **FR-2 (Champions Learnsets & Move Overrides)**: `pokemon_champions_moves` stores Champions-specific learnsets (`champions_learnsets.json`), distinct from mainline `learnsets.json`. `moves.champions_overrides` stores `champions_move_overrides.json` metadata.
- **FR-3 (Eligibility Provenance)**: `pokemon_eligibility` stores `dataset_version_id`, `pokemon_id`, `ruleset`, `status`, `confidence`, `verification`, `source_id`, `source_url`, `showdown_id`, `showdown_tier`, and `restrictions`. Every record must have at least one of `source_id` or `source_url` populated (enforced by preflight validation and a database `CHECK` constraint). Inferred/unverified entries are never auto-promoted.
- **FR-4 (Raw Championship Results & Competitive Stats)**:
  - `championship_results` preserves raw event-placement records (`event_id`, `event_name`, `event_dates`, `ruleset`, `division`, `placement`, `player`, `record`, `team_pokemon_ids`, `team_status`, `source_url`, `country`).
  - `competitive_stats` stores `dataset_version_id`, `pokemon_id`, `ruleset`, `source_id`, `source_url`, `grouping`, `period_label`, `usage_pct`, `win_rate_pct`, `top_cut_pct`, `championship_pct`, and `sample_size`. Missing values remain `NULL`.
- **FR-5 (Idempotent Transactional Ingestion & Version Immutability)**:
  - Same `version` + same `source_checksum` -> idempotent re-import.
  - Same `version` + different `source_checksum` -> reject with validation error (never overwrite).
  - New `version` -> create a separate snapshot and set `is_active = True` only after all ingestion and validation checks succeed; any validation or FK failure rolls back the entire transaction.
- **FR-6 (Read-Only APIs)**: `GET /api/datasets/current`, `GET /api/pokemon` (paginated + filters), `GET /api/pokemon/{pokemon_id}` (detail + Mega links + Champions moves + eligibility + stats).
- **FR-7 (Frontend Explorer)**: Displays Pokémon cards with artwork (or clean fallback when `null`), `TypeBadge`s, Mega indicator, eligibility confidence pill, and detail modal.

---

## 4. Non-Functional Requirements

- **NFR-1 (Performance Target & Benchmark)**: `GET /api/pokemon` targets `< 200ms` p95 response time for paginated queries (`page_size <= 50`) using indexed PostgreSQL queries, verified via a repeatable integration benchmark (20 sequential requests after 1 warm-up against `pokedraft_test` seeded with v1.3.2, asserting `p95 < 200ms`).
- **NFR-2**: API responses never expose raw SQL errors or internal stack traces.
- **NFR-3**: Frontend catalog renders cleanly with Loading, Empty, and Error states.

---

## 5. Testable Acceptance Criteria

- [ ] **AC-1 (Dataset-Version Isolation & Historical Preservation)**: Importing `1.3.2` and a second test version `1.3.3-test` preserves both versions' rows independently across **all** dataset-version-scoped tables (`types`, `type_matchups`, `moves`, `abilities`, `pokemon_forms`, `pokemon_types`, `pokemon_abilities`, `mega_evolutions`, `pokemon_champions_moves`, `pokemon_eligibility`, `championship_results`, `competitive_stats`); switching `is_active` updates `GET /api/datasets/current` while enforcing the single-active-version DB constraint.
- [ ] **AC-2 (Repeated Import Idempotency & Version Immutability)**: Re-running ingestion for `1.3.2` with the same `source_checksum` produces identical row counts (`1,579` `pokemon_forms`, `97` `mega_evolutions`, `382` `pokemon_eligibility`, `24` `championship_results`) with zero duplicate key errors; re-running `1.3.2` with a different `source_checksum` is rejected.
- [ ] **AC-3 (Transaction Rollback)**: Simulated invalid JSON or missing FK during ingestion rolls back the entire transaction, leaving `0` partial rows.
- [ ] **AC-4 (Type & Move Referential Integrity)**: `pokemon_types.type_id` and `moves.type_id` enforce valid FKs to `types`; `pokemon_champions_moves` enforces valid FKs to `pokemon_forms` and `moves` within the same `dataset_version_id`.
- [ ] **AC-5 (Champions Learnset Ingestion)**: `pokemon_champions_moves` is populated from `champions_learnsets.json` for eligible forms.
- [ ] **AC-6 (Raw Championship Results)**: `championship_results` preserves all `24` raw event records with `event_id`, `ruleset`, `source_url`, and `event_dates`.
- [ ] **AC-7 (Multi-Period Competitive Stats & No M-C/M-D Mixing)**: `competitive_stats` accepts multiple `period_label` records for the same `(dataset_version_id, pokemon_id, ruleset, source_id, grouping)`, preserves `NULL` for missing metrics, and keeps `champions-mc` and `champions-md` rows strictly separated.
- [ ] **AC-8 (Separate Mega Entries)**: `charizard`, `charizard-mega-x`, and `charizard-mega-y` exist as 3 distinct `pokemon_forms` rows, with both Mega rows linked to `charizard` via `mega_evolutions.base_pokemon_id`.
- [ ] **AC-9 (Null Artwork & Missing Abilities)**: Forms with `official_artwork_url: null` and Megas with `abilities_status: "unavailable"` ingest cleanly and render without broken images or placeholder abilities.
- [ ] **AC-10 (API Performance & Suites)**: `GET /api/pokemon` achieves `p95 < 200ms` across 20 sequential requests (after 1 warm-up) against `pokedraft_test`; all unit tests, `pokedraft_test` integration tests, `ruff check .`, Vitest tests, and `tsc -b && vite build` pass.
