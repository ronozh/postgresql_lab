# postgresql_lab

Learning project: ingest vendor instrument files (JSONL) into PostgreSQL. Keep it simple; clarity over cleverness. Comments explain why, not what. Full docs: docs/index.html.

## Stack
Python 3.12, FastAPI (sync `def` endpoints; the one exception is the async SSE stream), SQLAlchemy 2.0 (declarative models, Core-style statements; no ORM Session), psycopg 3, PostgreSQL 16 (incl. LISTEN/NOTIFY), Alembic, pydantic-settings, boto3 (S3; MinIO locally), Docker Compose, pytest + testcontainers (Postgres, MinIO). Web page: React + Vite + TypeScript, served by nginx.

## Structure
- app/core/: config, logging, request_id (middleware + log record factory), errors (error kinds), sse (event-stream format). Imports nothing from features.
- app/db/: base.py (Base + naming convention), engine.py (get_engine), listener.py (one LISTEN connection per process, fanned out to subscribers; started in the lifespan in main.py), models/ (all tables, one file per domain; models/__init__.py imports them all). Imports nothing from features.
- app/storage/: FileSource protocol (exists, open_lines; both raise FileNotFoundError for a missing object), LocalFileSource (a folder, refuses keys outside it) and S3FileSource (boto3, path-style, streamed), picked by FILE_SOURCE through a registry in factory.py. Imports nothing from features.
- web/: the React page (src/), nginx.conf (serves it, forwards /ingest to api) and its own Dockerfile. Separate compose service on :8088. No front-end tests yet (agreed); check it in a browser.
- app/<feature>/: schemas, router, service, repository, reader, errors. Flat; split a file into a same-named subfolder only when it outgrows one file (e.g. reader.py -> parsers/ with one parser per vendor).
- Flow: router (HTTP only) -> service (business flow, owns the transaction) -> repository (SQL only, takes a Connection, never commits).
- Router gets the service via Depends.

## Errors
- Every business error subclasses a kind from app/core/errors.py (DomainError; NotFound, Conflict, InvalidInput). Feature errors live in that feature's errors.py.
- Routers contain no try/except for domain errors. The single exception handler in app/main.py owns the status codes (STATUS_BY_KIND).
- Services never import HTTP/FastAPI. The service still translates technical errors (e.g. IntegrityError + SQLSTATE) into domain errors.
- Never expose raw DB messages to clients: domain error messages are client-facing; raw text goes to the log.
- Add a new kind to app/core/errors.py only for a genuinely new HTTP category (with its status in STATUS_BY_KIND and a test).
- Status codes: 404 = the URL addresses something that doesn't exist; 422 = body is well-formed but breaks a rule or refers to missing data (e.g. a missing object key, a file that repeats an ISIN, later a price for an unknown ISIN); 409 = clashes with existing data (duplicate, file already loaded); 500 is never returned on purpose.

## Files
- Services never take paths: requests name an object key (instruments/<file>.jsonl), the service reads it through its FileSource and only sees parsed rows. read_jsonl(lines) opens nothing.
- Slow reads (S3) happen before the transaction opens.
- Key layout: one bucket (vendor-files), one prefix per kind of file: instruments/ now, prices/ later. Price files and bond reference files are always separate files; nothing may assume a combined file.
- The API container has no ./data mount; minio-init uploads ./data at start-up. Local and S3 sources share contract tests (tests/integration/storage/).
- MinIO images are pinned (minio/minio:RELEASE.2025-04-22T22-12-26Z, minio/mc:RELEASE.2025-08-13T08-35-41Z). The community edition no longer publishes images and these tags can't be pulled from a registry any more; swapping to another S3-compatible image changes only docker-compose.yml and tests/integration/conftest.py.

## Logging
- Every request gets an id (app/core/request_id.py): a pure ASGI middleware (not @app.middleware("http"), which interferes with streaming responses) reuses a well-formed incoming X-Request-ID (nginx sends $request_id) or generates one, keeps it in a ContextVar and returns it as X-Request-ID. Never log a raw client-supplied id.
- A log record factory (not a filter) puts request_id on every record; the format prints [%(request_id)s], "-" outside a request. Background tasks run inside the request, so a job's lines carry the POST's id.
- Known gap: Starlette's ServerErrorMiddleware is outside ours, so an unhandled 500 response has no X-Request-ID (its log line does).

## Connections
- The pool is configured by env (DB_POOL_SIZE, DB_MAX_OVERFLOW, DB_POOL_TIMEOUT, DB_POOL_RECYCLE in app/core/config.py, passed to create_engine in app/db/engine.py, logged once per process). Tune with env, not code.
- Budget: workers x (pool_size + max_overflow) + workers (one LISTEN each) <= max_connections minus headroom. Today 2 x 15 + 2 = 32 of 100; redo the sum when changing WEB_CONCURRENCY or the pool.

## Long-running work (ingest jobs)
- POST /ingest records an ingest_job row and returns 202; BackgroundTasks only dispatches run_ingest_job(job_id), which reads everything else from the row.
- The job row is the only truth: no job state in process memory (there are 2 workers). Data and final status commit in one transaction; failures are stored as client-safe messages.
- Every job change goes through repository.update_job: the UPDATE and pg_notify in the same transaction. Receivers re-read the row; the payload is only the id.
- Streams subscribe first, then read. Lost notifications are fine because every (re)connect re-reads. Don't add polling.
- Known gap: no heartbeat/sweep yet, so a worker killed mid-job leaves the job running.

## Growth rules
- New table: add it to app/db/models/<domain>.py, import it in models/__init__.py, then migrate.
- New feature: new app/<feature>/ with the same files; tables go in app/db/models/.
- Non-HTTP entry points (scheduled jobs, queue consumers): a thin jobs.py in the feature calling the same service.
- Cross-feature calls: only through the other feature's service or repository functions; dependencies one way, no cycles.
- Transactions: every write in a service has an outer method that owns the transaction (`with self._engine.begin() as conn`) and an inner `*_rows(conn, ...)` / `*_in(conn, ...)` method that takes a Connection and never commits. Only the top-level method of an action opens and commits; everything it calls (including other features' services) gets its conn. Do slow work (file reads, parsing, HTTP) before opening the transaction. Wrap the inner work in a savepoint (`conn.begin_nested()`) where a caller might recover from its error, or Postgres leaves the whole transaction aborted. Simple reads may keep their own connection.
- Pluggable implementations (mappers, check rules, handlers, publishers): looked up by key from a registry, one file per implementation, never if/else chains.
- Read and write APIs may later run as separate containers from the same image: keep routers thin, so splitting means separate read/write routers plus a second entry module, with no service changes.
- These are rules for later: don't create jobs.py, registries or split routers until needed.

## Database
- Models: declarative classes (`Mapped`, `mapped_column`, explicit column types) on `Base` from app/db/base.py; features import them from app.db.models. Repositories run Core-style statements (`insert(Model)`, `select(Model.col)`) on the passed Connection; ORM Session only for small single-row work, if ever.
- Schema changes only via Alembic, never create_all. After a schema change: new migration (autogenerate, then review), `alembic check` clean, `make docs` to regenerate docs/erd.mmd.
- Alembic and gen_erd see tables only via `import app.db.models`; tests/unit/test_db_models.py fails if a model module isn't imported there or a table lives elsewhere.
- Don't hard-code constraint names; the naming convention generates them.
- One business action = one transaction. Raw files are the source of truth; never silently drop or overwrite data.
- Duplicate policy: reject the whole file. A file is loaded completely or not at all; nothing is skipped, nothing overwritten. An ISIN repeated inside the file -> DuplicateInFile (InvalidInput), found in Python before any DB work, with line numbers. An ISIN already stored for the source -> DuplicateInstrument (Conflict), found by repository.existing_isins (one array parameter, isin = ANY(:isins), never IN with a bind per ISIN) inside ingest_rows's savepoint; the 23505 catch stays for races. Messages name the first 5 clashes. Not skip (ON CONFLICT DO NOTHING silently drops vendor data, and the job would say succeeded for a partial file); not upsert (silently overwrites what was stored; corrections are a later, explicit feature using payload_hash).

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
- `docker compose up --build` (runs `alembic upgrade head`, then the API on :8000 with 2 workers, docs at /docs; the page on :8088)
- `docker compose run --rm -v "$PWD:/code" api alembic revision --autogenerate -m "..."` (the mount writes the new file into the repo)
- `docker compose run --rm api alembic upgrade head | downgrade -1 | current | check`
- MinIO console: http://localhost:9001 (lab / labsecret). Upload a file: the console, or `docker compose run --rm --entrypoint sh -v "$PWD/data:/seed:ro" minio-init -c 'mc alias set local http://minio:9000 lab labsecret && mc cp /seed/<file>.jsonl local/vendor-files/instruments/'`
- `make docs` (regenerate the ER diagram); `docker compose down -v` (reset the database)

## Docs
- Keep docs/ (hand-written HTML, opens offline) and this file in sync when structure, endpoints or workflow change.
- docs/ is a course: Foundations pages are generic; project pages describe this code. walkthrough.html quotes app (and web/) files with line numbers: update it when a quoted file changes. Tutorial and recipe code is example code, not in the repo.
- Diagrams: hand-drawn inline SVG styled by docs/assets/style.css (`d-*` classes, no colours in the SVG), except the ER diagram, which is generated Mermaid. Update a diagram when what it shows changes.
