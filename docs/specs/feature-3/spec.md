# Feature 3 — Pokémon Valuation Engine: Specification

**Status:** Approved Requirements — Pending Implementation Plan Approval  
**Depends On:** Feature 1 (Foundation), Feature 2 (Pokémon Data Foundation)

---

## 1. Scope & Exclusions

### Included in Feature 3
- Deterministic, versioned valuation snapshots (`valuation_versions` and `pokemon_valuations`) scoped to an active `dataset_version_id` and `ruleset` (initially `champions-md`).
- Weighted scoring ($S_p$) with available-metric renormalization, midrank percentile calculation, and nonlinear base-bid rounding (`10 + 140 * p^1.5`, rounded half-up to multiples of `5`, clamped to `10–150`).
- Explicit `insufficient_data` handling when all 4 metrics are `NULL`.
- CLI command to compute and persist an immutable valuation snapshot.
- Read-only FastAPI valuation endpoints.
- React **Valuation Explorer** UI integrated with the existing Feature 1 design system.
- **Manual Override Integration Contract** (schema/interface contract only; no room-management or host-auth implementation).

### Excluded from Feature 3
- Room management, auction timers, bidding, or AI bidders.
- Modifying global valuation snapshots via manual overrides.
- Silently mixing `champions-mc` and `champions-md` statistics or incompatible groupings.

---

## 2. Functional Requirements

- **FR-1 (Eligibility Scope)**: Valuation applies **only** to Pokémon present in `pokemon_eligibility` for the target `dataset_version_id` and `ruleset` (initially `champions-md`, `382` forms).
- **FR-2 (Metric Weights & Renormalization)**:
  - Base weights: `usage_pct` = `0.35`, `win_rate_pct` = `0.30`, `top_cut_pct` = `0.20`, `championship_pct` = `0.15`.
  - `NULL` = missing (excluded from denominator); `0` = valid observed value (included).
  - Effective weight for each non-null metric: $w'_i = w_i / \sum_{j \in \text{available}} w_j$.
  - If all 4 metrics are `NULL`, `status = "insufficient_data"`, `score = NULL`, `percentile = NULL`, and `base_bid = NULL`.
- **FR-3 (Global Source Consistency)**:
  - Filter `competitive_stats` strictly by `dataset_version_id` and `ruleset` (never mix `champions-mc` into `champions-md`).
  - Select **one** compatible `(source_id, grouping, period_label)` for the entire valuation cohort using deterministic priority: (1) `source_id` in `["munchstats", "pikalytics"]`, (2) `grouping` in `["online_mega_separate", "mega_separate", "species_including_mega"]`, and (3) `period_label` descending (latest period first). Persist the exact selected `(source_id, grouping, period_label)` in `valuation_versions.config`. Never rely on database row-return order.
  - If a Pokémon is absent from the selected global source, its metrics remain `NULL`—never fall back to a different source per Pokémon.
- **FR-4 (Scoring, Midrank Percentile & Base Bid)**:
  - Normalize each available metric to `[0, 1]` across the eligible pool (min-max or max-scaling; documented in `plan.md`).
  - Compute weighted score $S_p \in [0, 1]$.
  - Compute **midrank percentile** $p \in [0, 1]$ across scored Pokémon; equal $S_p$ values receive equal $p$.
  - Base bid: $B(p) = 10 + 140 \cdot p^{1.5}$, rounded **half-up** to the nearest multiple of `5`, clamped to `[10, 150]`.
- **FR-5 (Immutable Valuation Snapshots)**:
  - `valuation_versions` records `id`, `dataset_version_id`, `ruleset`, `formula_version`, `config` (JSONB: weights, normalization method, source-selection policy, percentile method, rounding config), `is_active`, `created_at` (with single-active partial unique index per `(dataset_version_id, ruleset)`).
  - `pokemon_valuations` records `valuation_version_id`, `pokemon_id`, `raw_metrics`, `normalized_metrics`, `effective_weights`, `data_coverage`, `score`, `percentile`, `base_bid` (`NULL` when `insufficient_data`), `status` (`valued` | `insufficient_data`), and `source_provenance` (JSONB).
  - Completed snapshots are immutable; failed valuation runs roll back and never activate partial results.
- **FR-6 (Manual Override Integration Contract)**:
  - Schema/interface contract only (`room_id`, `pokemon_id`, `calculated_base_bid`, `override_base_bid` in `10–150` multiples of `5`, `host_player_id`, `reason`). Never mutates `pokemon_valuations`.
- **FR-7 (Read-Only APIs & UI)**:
  - `GET /api/valuations/current`
  - `GET /api/valuations` (paginated, filterable by `status`, `search`, `confidence`)
  - `GET /api/valuations/{pokemon_id}`
  - React **Valuation Explorer** displaying base bids, scores, percentiles, metric coverage, and `insufficient_data` badges.

---

## 3. Testable Acceptance Criteria

- [ ] **AC-1**: Valuation only scores `champions-md` eligible Pokémon (`382` forms), selects one global `(source_id, grouping, period_label)` for the entire cohort, performs no per-Pokémon fallback, and never mixes `champions-mc` stats.
- [ ] **AC-2**: Missing metrics (`NULL`) trigger available-metric renormalization; `0` is treated as a valid value; all-`NULL` Pokémon receive `status = "insufficient_data"`, `score = NULL`, `percentile = NULL`, and `base_bid = NULL`.
- [ ] **AC-3**: Equal $S_p$ scores receive identical midrank percentiles; `normalized_metrics` and `data_coverage` are persisted.
- [ ] **AC-4**: Valued base bids are multiples of `5` in `[10, 150]` using half-up rounding; `insufficient_data` base bids are `NULL`.
- [ ] **AC-5**: Valuation snapshots are immutable in `valuation_versions` / `pokemon_valuations`, failed runs never activate partial results, and inserting a `pokemon_valuations` row with a mismatched `dataset_version_id` is rejected by the database composite foreign key.
- [ ] **AC-6**: All backend unit tests, `pokedraft_test` integration tests, `ruff check .`, Vitest tests, and `tsc -b && vite build` pass.
