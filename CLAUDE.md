# postgresql_lab

Learning project: ingest vendor instrument files (JSONL) into PostgreSQL. Keep it simple; clarity over cleverness. Comments explain why, not what.

## Stack
Python 3.12, FastAPI (sync `def` endpoints), SQLAlchemy 2.0 Core (no ORM), psycopg 3, PostgreSQL 16, Alembic, pydantic-settings, Docker Compose, pytest + testcontainers.

## Structure
- app/core/: config (Settings), logging, engine (`get_engine()`, lazy), shared MetaData with naming convention. Imports nothing from features.
- app/<feature>/ (instrument now, price later): models, schemas, router, service, repository, reader, errors.
- Flow: router (HTTP only) -> service (business flow, owns `engine.begin()`) -> repository (SQL only, takes a Connection, never commits).
- Service raises domain errors (errors.py); router maps them to HTTP status codes (InputFileNotFound 404, DuplicateInstrument 409).
- Router gets the service via `Depends(get_instrument_service)` so tests can override it.
- Cross-feature: a feature may call another only through its service or repository functions; never import another feature's internals (reader, router, schemas, errors). No import cycles. core imports nothing from features.

## Database
- Schema changes only via Alembic: edit models.py, autogenerate, review the script, upgrade. Never use create_all.
- A new feature's models.py must be imported in alembic/env.py, or autogenerate will try to drop its tables.
- Don't hard-code constraint names; the MetaData naming convention generates them.
- One business action = one transaction. Raw files are the source of truth; never silently drop or overwrite data.

## Tests
- unit: no DB, no HTTP. api: TestClient + fake service. integration: real Postgres via testcontainers with migrations applied.
- `.venv/bin/pytest tests/unit tests/api` (fast), `.venv/bin/pytest tests/integration` (needs Docker).
- Host python3 may not be 3.12: create the venv with `uv venv --python 3.12 .venv && uv pip install -r requirements-dev.txt`.

## Commands
- `docker compose up --build` (runs `alembic upgrade head`, then the API on :8000, docs at /docs)
- `docker compose run --rm -v "$PWD:/code" api alembic revision --autogenerate -m "..."` (the mount writes the new file into the repo)
- `docker compose run --rm api alembic upgrade head | downgrade -1 | current | check`
- `docker compose down -v` (reset the database)
