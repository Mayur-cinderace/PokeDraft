# PokéDraft — Project Constitution

**Status:** Active Governance Document  
**Applies To:** All PokéDraft features, specifications, plans, and implementations

## 1. Server-Authoritative Architecture
- The FastAPI backend is the single source of truth for all application state, dataset ingestion, eligibility rules, valuations, room membership, auction timers, bid ordering, credit balances, and AI decisions.
- Clients send intents and render authoritative state snapshots; business rules must never be enforced solely in frontend code.

## 2. Clear Separation of Concerns
- **Frontend (`frontend/`)**: Presentational React/TypeScript components, design system tokens, and state-synchronization hooks. Zero domain/business rules in JSX.
- **Backend API (`backend/app/api/`)**: Request parsing, response serialization, HTTP/WebSocket transport, and input validation.
- **Domain & Data Access (`backend/app/domain/`, `backend/app/services/`, `backend/app/models/`)**: Pure business logic, SQLAlchemy models, and transactional repository/service operations.

## 3. PostgreSQL as Persistent Database
- PostgreSQL (via `asyncpg` and SQLAlchemy 2.0 async) is the sole persistent relational store.
- All schema changes must be managed through versioned Alembic migrations.
- Integration tests must run against an isolated test database (`pokedraft_test`) and never against the development database.

## 4. Data Provenance and Versioning
- External datasets (e.g., `pokemon-data` v1.3.2) must never be treated as unversioned truth.
- Every ingested dataset release, ruleset, eligibility record, and competitive statistic must retain its `dataset_version`, `source_id`/`source_url`, `ruleset`, and retrieval/period metadata.
- Raw source files in `data/source/` are immutable inputs and must never be modified in place.

## 5. Explicit Validation of External Datasets
- All external JSON/CSV datasets must be validated (schema, referential integrity, duplicate detection, and null-vs-zero semantics) before any database write occurs.
- Missing competitive metrics must remain `NULL` and must never be silently coerced to `0`.
- Unverified or inferred eligibility entries must never be silently promoted to `confirmed`.

## 6. Transactional Consistency
- Multi-table writes (such as dataset imports, bid acceptance, credit deductions, and roster allocations) must execute inside explicit PostgreSQL transaction boundaries.
- Failed operations must roll back cleanly without leaving partial state.

## 7. Security and Input Validation
- All API inputs and query parameters must be validated with Pydantic schemas.
- Error responses must never leak database credentials, connection strings, or raw stack traces.
- Reconnection tokens and sensitive credentials must be cryptographically generated and stored hashed.

## 8. Automated Testing Requirements
- Every feature must include unit tests (mocked/isolated, no live DB or running backend required) and integration tests (against `pokedraft_test`).
- Backend linting (`ruff check .`), frontend type-checking and build (`tsc -b && vite build`), and test suites (`pytest`, `vitest`) must pass before a feature is declared complete.

## 9. Maintainable and Modular Implementation
- Each feature must be delivered as a focused vertical slice with clear module boundaries, typed interfaces, and minimal coupling.

## 10. No Unapproved Dependencies or Architectural Changes
- Do not introduce new infrastructure (e.g., Redis, Kafka, external microservices) or unapproved libraries without explicit architectural approval.
- Reproducible lockfiles (`backend/uv.lock`, `frontend/package-lock.json`) must be maintained.

## 11. Spec-Driven Development Gate
- No application code, database migrations, or dependency installations may begin for any feature until its specification (`spec.md`) and implementation plan (`plan.md`) have been reviewed and explicitly approved.
