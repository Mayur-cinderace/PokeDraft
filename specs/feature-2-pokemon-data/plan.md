# Feature 2 — Pokémon Data Foundation: Implementation Plan

**Status:** Revised — Pending Approval  
**Depends On:** Feature 1 (Approved & Complete), `specs/constitution.md`, `specs/feature-2-pokemon-data/spec.md`

---

## 1. Proposed Normalized PostgreSQL Schema (13 Tables: 1 Root + 12 Version-Scoped)

To guarantee historical dataset releases remain reproducible and never overwritten by later imports, `dataset_versions` serves as the single root table and all **12 version-scoped child tables** use `dataset_version_id` (with composite `(dataset_version_id, id)` primary keys on reference tables):

1. `dataset_versions`: `id` (PK, serial), `version` (unique str, e.g. `"1.3.2"`), `retrieved_at` (date), `source_checksum` (str), `manifest` (JSONB), `is_active` (bool), `created_at` (timestamptz) — partial unique index `uq_dataset_versions_single_active` on `(is_active) WHERE is_active = true`.
2. `types`: `dataset_version_id` (PK, FK -> `dataset_versions.id`), `id` (PK, str e.g. `"fire"`), `pokeapi_id` (int).
3. `type_matchups`: `dataset_version_id` (PK), `attacking_type_id` (PK), `defending_type_id` (PK), `damage_multiplier` (numeric) — composite FKs to `types(dataset_version_id, id)` for both `attacking_type_id` and `defending_type_id`.
4. `pokemon_forms`: `dataset_version_id` (PK, FK -> `dataset_versions.id`), `id` (PK, str e.g. `"charizard-mega-x"`), `pokeapi_pokemon_id` (int), `pokeapi_form_id` (int), `species_id` (str, indexed), `national_dex_number` (int, indexed), `generation` (int), `species_name` (str), `display_name` (str, indexed), `form_name` (str|null), `category` (str, indexed), `is_battle_only` (bool), `is_legendary` (bool), `is_mythical` (bool), `abilities_status` (str), `hp` / `attack` / `defense` / `sp_attack` / `sp_defense` / `speed` (int), `official_artwork_url` (str|null).
5. `pokemon_types`: `dataset_version_id` (PK), `pokemon_id` (PK), `slot` (PK, int), `type_id` (str) — composite FKs to `pokemon_forms(dataset_version_id, id)` and `types(dataset_version_id, id)`.
6. `abilities`: `dataset_version_id` (PK, FK -> `dataset_versions.id`), `id` (PK, str), `pokeapi_id` (int), `name` (str|null), `generation` (int), `is_main_series` (bool), `short_effect` (text|null).
7. `pokemon_abilities`: `dataset_version_id` (PK), `pokemon_id` (PK), `ability_id` (str), `slot` (PK, int), `is_hidden` (bool) — composite FKs to `pokemon_forms` and `abilities`.
8. `mega_evolutions`: `dataset_version_id` (PK), `pokemon_id` (PK), `base_pokemon_id` (str, indexed), `required_item` (str|null), `required_move` (str|null), `base_link_source` (str) — composite FKs to `pokemon_forms` for both `pokemon_id` and `base_pokemon_id`.
9. `moves`: `dataset_version_id` (PK, FK -> `dataset_versions.id`), `id` (PK, str), `pokeapi_id` (int), `name` (str), `type_id` (str) — composite FK to `types(dataset_version_id, id)`, `damage_class` (str), `power` (int|null), `pp` (int|null), `accuracy` (int|null), `priority` (int), `champions_overrides` (JSONB|null).
10. `pokemon_champions_moves`: `dataset_version_id` (PK), `pokemon_id` (PK), `move_id` (PK) — composite FKs to `pokemon_forms` and `moves`.
11. `pokemon_eligibility`: `id` (PK, serial), `dataset_version_id` (FK -> `dataset_versions.id`), `pokemon_id` (str), `ruleset` (str), `status` (str), `confidence` (str, indexed), `verification` (str), `source_id` (str|null), `source_url` (str|null), `showdown_id` (str|null), `showdown_tier` (str|null), `restrictions` (str|null) — composite FK to `pokemon_forms`, unique `(dataset_version_id, pokemon_id, ruleset)`, `CHECK (source_id IS NOT NULL OR source_url IS NOT NULL)`.
12. `championship_results`: `id` (PK, serial), `dataset_version_id` (FK -> `dataset_versions.id`), `event_id` (str, indexed), `event_name` (str), `event_dates` (str|null), `ruleset` (str, indexed), `division` (str, non-null default `""` when absent in source), `placement` (int), `player` (str), `record` (str|null), `team_pokemon_ids` (JSONB|null), `team_status` (str|null), `source_url` (str|null), `country` (str|null) — unique `(dataset_version_id, event_id, division, placement, player)`.
13. `competitive_stats`: `id` (PK, serial), `dataset_version_id` (FK -> `dataset_versions.id`), `pokemon_id` (str), `ruleset` (str), `source_id` (str), `source_url` (str|null), `grouping` (str), `period_label` (str, non-null default `""`), `usage_pct` (numeric|null), `win_rate_pct` (numeric|null), `top_cut_pct` (numeric|null), `championship_pct` (numeric|null), `sample_size` (int|null) — composite FK to `pokemon_forms`, unique `(dataset_version_id, pokemon_id, ruleset, source_id, grouping, period_label)`.

---

## 2. Data Ingestion Pipeline (`backend/app/services/ingestion.py`)

1. **Pre-Flight Validation (Zero DB writes)**: Validate JSON files with Pydantic schemas, verify every `pokemon_eligibility` record has at least one of `source_id` or `source_url` populated, and verify in-memory referential integrity (`pokemon_types.type_id`, `type_matchups` type IDs, `moves.type_id`, `pokemon_abilities.ability_id`, `mega_evolutions.base_pokemon_id`, `eligibility.pokemon_id`, `champions_learnsets.pokemon_id` & `move_id`, `championship_results.team_pokemon_ids`, and `competitive_stats.pokemon_id`).
2. **Transactional Upsert & Version Immutability**: Compute `source_checksum` and `manifest`. If `version` already exists with a different `source_checksum`, abort and raise a validation error. If `version` exists with the same `source_checksum`, perform idempotent upsert. If `version` is new, insert `dataset_versions` (`is_active=False`), populate all **12 version-scoped tables**, and set `is_active=True` only after all inserts/validations succeed. Any error triggers `rollback()`.
3. **CLI Entrypoint**: `python -m app.cli.ingest_pokemon_data --source ../data/source/pokemon-data`

---

## 3. Backend & Frontend Architecture

- **Backend**:
  - `GET /api/datasets/current` — active `dataset_version` + summary counts.
  - `GET /api/pokemon` — paginated list (`page`, `page_size <= 50`) with filters (`search`, `type`, `category`, `eligible_only`, `confidence`) scoped to active `dataset_version_id`.
  - `GET /api/pokemon/{pokemon_id}` — full detail including `mega_forms` / `base_pokemon`, `abilities`, `champions_moves`, `eligibility` (with `source_url`), and `competitive_stats[]`.
- **Frontend**:
  - `src/types/pokemon.ts`, `src/api/pokemonClient.ts`, `src/components/pokemon/PokemonCatalog.tsx`, `src/components/pokemon/PokemonDetailModal.tsx`, and navigation toggle in `App.tsx`.

---

## 4. Migration, Testing & Implementation Sequence

1. **Migration**: `alembic revision --autogenerate -m "feature_2_pokemon_data"` on top of `0001_baseline`.
2. **Implementation Sequence**: SQLAlchemy models -> Alembic migration -> Pydantic schemas & ingestion service -> CLI -> Read-only APIs -> Frontend catalog/detail UI -> Unit & integration tests.
3. **Testing**:
   - **Unit (`tests/unit/`)**: Schema validation, null-vs-zero preservation, Mega linking, mocked API responses.
   - **Integration (`tests/integration/`, strictly `pokedraft_test`)**: Full v1.3.2 ingestion, historical version isolation (`1.3.2` + `1.3.3-test`), idempotency & checksum-mismatch rejection, rollback, FK integrity, multi-period stats, and repeatable `< 200ms` p95 `GET /api/pokemon` benchmark (20 sequential requests after 1 warm-up against `pokedraft_test` seeded with v1.3.2).
   - **Frontend (`Vitest + RTL`)**: Catalog filtering, `null` artwork fallback, `null` stat `N/A` rendering, Mega navigation.
