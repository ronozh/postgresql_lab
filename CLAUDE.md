# postgresql_lab

Learning project: ingest vendor instrument files (JSONL) into PostgreSQL. Keep it simple; clarity over cleverness. Comments explain why, not what. Full docs: docs/index.html.

## Stack
Python 3.12, FastAPI (sync `def` endpoints), SQLAlchemy 2.0 (declarative models, Core-style statements; no ORM Session), psycopg 3, PostgreSQL 16, Alembic, pydantic-settings, Docker Compose, pytest + testcontainers.

## Structure
- app/core/: config (Settings), logging, engine (`get_engine()`, lazy), `Base` (DeclarativeBase) with the naming convention. Imports nothing from features.
- app/<feature>/ (instrument now, price later): models, schemas, router, service, repository, reader, errors.
- Flow: router (HTTP only) -> service (business flow, owns `engine.begin()`) -> repository (SQL only, takes a Connection, never commits).
- Service raises domain errors (errors.py); router maps them to HTTP status codes.
- Router gets the service via `Depends(get_instrument_service)` so tests can override it.
- Cross-feature: a feature may call another only through its service or repository functions; never import another feature's internals (reader, router, schemas, errors). No import cycles. core imports nothing from features.

## Database
- Models: declarative classes (`Mapped`, `mapped_column`, explicit column types) on `Base` from app/core/db.py. Repositories run Core-style statements (`insert(Model)`, `select(Model.col)`) on the passed Connection; ORM Session only for small single-row work, if ever.
- Schema changes only via Alembic, never create_all. After a schema change: new migration (autogenerate, then review), `alembic check` clean, `make docs` to regenerate docs/erd.mmd.
- A new feature's models.py must be imported in alembic/env.py, or autogenerate will try to drop its tables.
- Don't hard-code constraint names; the naming convention generates them.
- One business action = one transaction. Raw files are the source of truth; never silently drop or overwrite data.

## TDD (default for every change)
- Every behaviour change starts with a failing test at the lowest level that can express it. Run it; it must fail for the expected reason.
- Implement the minimum to pass. Refactor only when green.
- Done only when `.venv/bin/pytest` (all levels) passes.
- Never delete or weaken a test to make it pass; ask first.

## Tests
- unit: no DB, no HTTP. api: TestClient + fake service. integration: real Postgres via testcontainers with migrations applied.
- Layout: tests/<level>/<feature>/, data in tests/fixtures/<feature>/.
- `.venv/bin/pytest tests/unit tests/api` (fast), `.venv/bin/pytest tests/integration` (needs Docker).
- Host python3 may not be 3.12: `uv venv --python 3.12 .venv && uv pip install -r requirements-dev.txt`.

## Commands
- `docker compose up --build` (runs `alembic upgrade head`, then the API on :8000, docs at /docs)
- `docker compose run --rm -v "$PWD:/code" api alembic revision --autogenerate -m "..."` (the mount writes the new file into the repo)
- `docker compose run --rm api alembic upgrade head | downgrade -1 | current | check`
- `make docs` (regenerate the ER diagram); `docker compose down -v` (reset the database)

## Docs
- Keep docs/ (hand-written HTML, opens offline) and this file in sync when structure, endpoints or workflow change.
- Diagrams: hand-drawn inline SVG styled by docs/assets/style.css (`d-*` classes, no colours in the SVG), except the ER diagram, which is generated Mermaid. Update a diagram when what it shows changes.
