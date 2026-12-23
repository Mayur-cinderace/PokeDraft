# Feature 3 — Pokémon Valuation Engine: Implementation Plan

**Status:** Draft — Pending Approval  
**Depends On:** `docs/specs/feature-3/spec.md`, Feature 1 & Feature 2

---

## 1. Existing Architecture Assessment

- **Backend**: FastAPI (`backend/app/main.py`), async SQLAlchemy 2.0 + `asyncpg` (`backend/app/core/database.py`), Alembic (`0001_baseline` -> `0002_feature_2_pokemon_data`).
- **Feature 2 Tables**: `dataset_versions` + 12 version-scoped tables. `competitive_stats` stores `ruleset` (`champions-mc` vs `champions-md`), `source_id`, `grouping`, `period_label`, `usage_pct`, `win_rate_pct`, `top_cut_pct`, `championship_pct`, `sample_size`.
- **Dataset Reality Check (v1.3.2)**:
  - `champions-md` has `63` rows in `md_online_stats.json` (`pikalytics` / `munchstats`, `grouping = online_mega_separate`, `period_label = "2026-12"`). `championship_pct` is `NULL` for all `champions-md` rows.
  - The remaining `champions-md` eligible Pokémon have no `champions-md` stats and will receive `status = "insufficient_data"`.
- **Frontend**: React 19 + TypeScript + Vite + Tailwind CSS (`frontend/src/App.tsx`, `design-system/`, `components/pokemon/`).

---

## 2. Database Schema & Alembic Migration (`0003_feature_3_valuation`)

1. `valuation_versions`:
   - `id` (PK, serial), `dataset_version_id` (FK -> `dataset_versions.id`), `ruleset` (str), `formula_version` (str, e.g. `"v1"`), `config` (JSONB: weights, normalization method, selected global `(source_id, grouping, period_label)` & priority, percentile method, rounding config), `is_active` (bool), `created_at` (timestamptz).
   - `UniqueConstraint("id", "dataset_version_id", name="uq_valuation_versions_id_dataset_version")`.
   - Partial unique index `uq_valuation_versions_single_active` on `(dataset_version_id, ruleset) WHERE is_active = true`.
2. `pokemon_valuations`:
   - `id` (PK, serial), `valuation_version_id` (int), `dataset_version_id` (int), `pokemon_id` (str) — composite FK `(valuation_version_id, dataset_version_id)` -> `valuation_versions(id, dataset_version_id)` AND composite FK `(dataset_version_id, pokemon_id)` -> `pokemon_forms(dataset_version_id, id)`.
   - `status` (str: `valued` | `insufficient_data`), `score` (Numeric(8, 6)|null), `percentile` (Numeric(8, 6)|null), `base_bid` (Integer|null), `raw_metrics` (JSONB), `normalized_metrics` (JSONB), `effective_weights` (JSONB), `data_coverage` (JSONB), `source_provenance` (JSONB).
   - Unique constraint `(valuation_version_id, pokemon_id)`, `CheckConstraint("base_bid IS NULL OR (base_bid >= 10 AND base_bid <= 150 AND base_bid % 5 = 0)")`.

---

## 3. Algorithms & Source Selection

- **Global Source Consistency**: For `champions-md`, select **one** compatible `(source_id, grouping, period_label)` for the entire cohort using deterministic tie-breaking: (1) `source_id` priority `["munchstats", "pikalytics"]`, (2) `grouping` priority `["online_mega_separate", "mega_separate", "species_including_mega"]`, (3) `period_label` descending (latest first). Persist the exact selected `(source_id, grouping, period_label)` in `valuation_versions.config`; never rely on DB row-return order or fall back per Pokémon.
- **Metric Normalization**: Maximum scaling `normalized_metric = metric_value / max_available_metric_value` independently per metric across the selected cohort (`0` if `max == 0`, `NULL` preserved).
- **Midrank Percentile**: For $N$ valued Pokémon, if $k$ items share score $S_p$ at sorted 0-based indices $[i, i+k-1]$, midrank $= i + (k - 1) / 2$, and $p = \text{midrank} / (N - 1)$ (or `0.5` if $N = 1$).
- **Base Bid**: `Decimal(10) + Decimal(140) * (p ** Decimal("1.5"))`, rounded half-up (`ROUND_HALF_UP`) to nearest multiple of `5`, clamped to `[10, 150]`.

---

## 4. Manual Override Integration Contract (Feature 4+ Interface)

Define a pure Pydantic schema `BaseBidOverrideContract` (`room_id: str`, `pokemon_id: str`, `calculated_base_bid: int | None`, `override_base_bid: int` with `10 <= override_base_bid <= 150` and `override_base_bid % 5 == 0`, `host_player_id: str`, `reason: str | None = None`) without creating room tables.

---

## 5. Exact Files to Create & Modify

- **Backend**:
  - `[NEW] backend/app/models/valuation.py`
  - `[NEW] backend/alembic/versions/0003_feature_3_valuation.py`
  - `[NEW] backend/app/schemas/valuation.py`
  - `[NEW] backend/app/services/valuation.py`
  - `[NEW] backend/app/cli/compute_valuations.py`
  - `[NEW] backend/app/api/valuation.py`
  - `[MODIFY] backend/app/main.py` (register `valuation_router`)
  - `[NEW] backend/tests/unit/test_valuation_unit.py`
  - `[NEW] backend/tests/integration/test_valuation_integration.py`
- **Frontend**:
  - `[NEW] frontend/src/types/valuation.ts`
  - `[NEW] frontend/src/api/valuationClient.ts`
  - `[NEW] frontend/src/components/valuation/ValuationExplorer.tsx`
  - `[MODIFY] frontend/src/App.tsx` (add **Valuations** tab)
  - `[NEW] frontend/src/__tests__/ValuationExplorer.test.tsx`

---

## 6. Implementation Order & Testing

1. SQLAlchemy models & Alembic `0003` migration -> 2. Pure valuation math & source-selection service + unit tests -> 3. CLI & integration tests on `pokedraft_test` -> 4. Read-only APIs -> 5. React `ValuationExplorer` + Vitest tests -> 6. `ruff check .` & `tsc -b && vite build`.

---

## 7. Status & Decisions

All major architectural decisions (global source consistency, `base_bid = NULL` for `insufficient_data`, maximum scaling, `formula_version`, and `BaseBidOverrideContract` with `room_id`) are now resolved. Ready for explicit approval to begin Feature 3 implementation.
