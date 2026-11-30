# postgresql_lab

A learning project: `POST /ingest` starts a background job that reads a JSONL
file of bonds from an S3 bucket (MinIO locally) and writes the rows into
PostgreSQL, a small React page shows
the job's status and progress live, and `GET /instruments/{source}/{isin}`
reads a row back. It runs on FastAPI (sync, plus one async event stream),
SQLAlchemy 2.0 (declarative models, Core-style statements), psycopg 3,
Alembic, Postgres LISTEN/NOTIFY, boto3 + MinIO, React + Vite behind nginx, and Docker
Compose.

**Full documentation:** open [`docs/index.html`](docs/index.html) in a
browser. It works offline and is written as a course:

- **Foundations**: how uvicorn, FastAPI, Pydantic, dependency injection,
  middleware, logging and SQLAlchemy work, with this repo as the example.
- **This codebase**: structure, start-up, a line-by-line code walkthrough,
  the request lifecycle, data model and API.
- **Building**: rules for each layer, recipes for common changes, an
  end-to-end tutorial that adds a new feature, migrations, testing and TDD.

This README is the short practical version.

## Quick start

```bash
docker compose up --build
```

On startup MinIO (local S3) comes up and the one-shot `minio-init` creates the
bucket `vendor-files` and uploads `./data/*.jsonl` under `instruments/`
(console: http://localhost:9001, `lab` / `labsecret`). Then the `api`
container runs `alembic upgrade head` and starts the API on
http://localhost:8000 with two worker processes. Interactive docs are
at `/docs`. The `web` container serves the page on **http://localhost:8088**
(nginx; it also forwards `/ingest` to the API).

### Watch an ingest live

Open http://localhost:8088, keep the object key `instruments/bonds_100.jsonl` (100 instruments)
and a source, and click **Start**. The status goes Queued → Ingesting… with
a progress bar → Complete in about 10 s (Compose sets
`INGEST_SIMULATED_DELAY_PER_ROW_SECONDS: "0.1"`). Start the same file and
source again and it ends **Failed**: "Instrument already exists for this
source".

How it works: the POST records an `ingest_job` row and answers 202; a
background task does the work, committing each status change with
`pg_notify`; each worker's single `LISTEN` connection passes notifications to
the open Server-Sent Events streams, which re-read the row and push it to the
browser. Details: docs → Request lifecycle.

> **Coming from iteration 1?** Run `docker compose down -v` first. The old
> volume holds a table made by `create_all` with no Alembic version, so the
> first migration fails with `relation "instrument_source" already exists`.
> See [Adopting Alembic on an existing database](#adopting-alembic-on-an-existing-database).

```bash
curl -s localhost:8000/health
# {"status":"ok","database":"ok"}

curl -s -i -X POST localhost:8000/ingest \
  -H 'Content-Type: application/json' \
  -d '{"object_key": "instruments/bonds.jsonl", "source": "VENDOR_A"}'
# HTTP/1.1 202 Accepted
# location: /ingest/jobs/<job_id>
# {"job_id":"<job_id>","status":"queued"}

curl -s localhost:8000/ingest/jobs/<job_id>          # the job's state
curl -s -N localhost:8000/ingest/jobs/<job_id>/events  # the same, live (SSE)
# data: {"job_id":"…","status":"running","rows_total":10,"rows_processed":4,…}
# …
# data: {"job_id":"…","status":"succeeded","rows_total":10,"rows_processed":10,…}
```

`object_key` is the file's key in the bucket, never a server path: the API
doesn't mount `./data`; it reads through S3. A missing object or a malformed
key (absolute, `..`) is a 422. To add a file, upload it in the MinIO console
or with `mc` (docs → File storage). To see the log lines: `docker compose logs -f api`. Each line has the
request's id in brackets, the same as the response's `X-Request-ID` header:
`docker compose logs api | grep <id>` follows one ingest from POST to job end. To also see the SQL,
set `SQL_ECHO: "true"` in `docker-compose.yml`.

Check the rows:

```bash
docker compose exec db psql -U lab -d lab -c "
  SELECT id, isin, source, payload->>'name' AS name, payload->>'coupon_rate' AS coupon
  FROM instrument_source ORDER BY id;"
```

`->>` extracts a JSONB field as text. `->` would return it as JSONB.

Or read one row back through the API:

```bash
curl -s localhost:8000/instruments/VENDOR_A/AU0000ACGB03
# {"isin":"AU0000ACGB03","source":"VENDOR_A","payload":{...},"received_at":"..."}
curl -s localhost:8000/instruments/VENDOR_B/AU0000ACGB03
# 404 {"detail":"Instrument not found: source=VENDOR_B isin=AU0000ACGB03"}
```

### Ingesting the same file twice fails, and that's correct

```bash
# same request again: 202, but the job ends failed
curl -s localhost:8000/ingest/jobs/<job_id>
# {…,"status":"failed",…,"error":"Instrument already exists for this source: source=VENDOR_A
#   isin=AU0000ACGB01, AU0000ACGB02, AU0000ACGB03, AU0000ACGB04, AU0000ACGB05 and 5 more",…}

docker compose logs api
# WARNING [<request id>] app.instrument.service: Instruments already stored, nothing inserted: source=VENDOR_A count=10
# WARNING [<request id>] app.instrument.service: Ingest job failed: job_id=… error=Instrument already exists …
```

- The policy is **reject the whole file**: a file is loaded completely or not
  at all, nothing skipped, nothing overwritten. Before inserting, the service
  asks which of the file's ISINs are already stored for the source, and names
  them (first five). A file that repeats an ISIN is rejected before any
  database work, with the line numbers. Skipping duplicates would silently
  drop vendor data; upserting would silently overwrite what was stored.
- The unique constraint on `(isin, source)` stays as the final guard: if two
  jobs race past the check, it fires for the second one.
- On that race path Postgres stops at the first violation and reports only
  the first clashing key. That raw text goes to the log; the client gets a
  clean message, never database text (constraint names, SQL).
- The rows and the job's final status are one transaction (`engine.begin()`
  in `run_ingest_job`), so it all rolls back: the table still has exactly 10
  rows, and a separate transaction marks the job `failed`.
- When an insert did run and was rolled back (the race path), its identity
  values are not given back (sequences ignore rollbacks), so the next
  successful insert has a gap in `id`. That is expected. Never rely on ids
  being contiguous.

The same file under `"source": "VENDOR_B"` succeeds (20 rows), because each
`(isin, source)` pair is new.

Reset everything with `docker compose down -v`. `-v` also deletes the
database volume.

### After changing the code

```bash
docker compose up --build -d   # rebuild the images; the data volume is kept
```

This also rebuilds the page: `web/Dockerfile` runs `npm ci` and `npm run
build` (type check + Vite build) inside the image, so Node is only needed on
your machine to type-check locally (`cd web && npm install && npm run build`).

The running container keeps its old image until you rebuild, so a new
endpoint answers `{"detail":"Not Found"}` until then (`curl -s` hides the
404 status; add `-i` to see it). On start, `alembic upgrade head` applies only
the migrations the database is missing. You only need `down -v` to empty the
database, or when the volume predates Alembic (no `alembic_version` table).

If `localhost:8000` and `127.0.0.1:8000` give different answers, another
process is listening on `127.0.0.1:8000`: check with
`lsof -nP -iTCP:8000 -sTCP:LISTEN`. More in the docs: Bootstrap →
Troubleshooting.

## Project structure

```
app/
  main.py              create the app (lifespan starts the listener), routers, the domain-error handler, /health
  core/                config, logging, request_id (X-Request-ID + log field), errors (the error kinds), sse
  db/                  base.py (Base + naming convention), engine.py, listener.py (one LISTEN
                       connection per process), models/ (every table)
  storage/             FileSource (exists, open_lines): local.py (a folder), s3.py (boto3),
                       factory.py (picked by FILE_SOURCE)
  instrument/          schemas, router, service, repository, reader, errors
alembic/               env.py (one `import app.db.models`) + versions/
scripts/entrypoint.sh  alembic upgrade head, then uvicorn
scripts/gen_erd.py     ER diagram from the models (make docs)
docs/                  offline HTML docs + generated erd.mmd
tests/                 unit/<feature>/  api/<feature>/  integration/<feature>/  fixtures/<feature>/
web/                   the page: Vite + React + TypeScript (src/), nginx.conf, Dockerfile (Node builds, nginx serves)
data/                  sample files, uploaded to MinIO by minio-init: bonds.jsonl (10), bonds_100.jsonl (100)
```

Why this shape:

- **Folders by feature, not by technical layer.** The business code for
  instruments lives in `app/instrument/`; a future `app/price/` copies the
  same files. Dependencies point one way: router → service → repository →
  `app/db` → `app/core`. Neither `app/db/` nor `app/core/` imports anything
  from features.
- **Every table in one place: `app/db/models/`.** One module per domain, all
  imported by `app/db/models/__init__.py`. Opening one folder shows the whole
  schema, and Alembic and the ER diagram need just one import.
  `tests/unit/test_db_models.py` fails if a module isn't imported there or a
  table is defined anywhere else.
- **Router: HTTP only.** It knows routes and Pydantic schemas, nothing about
  SQL, and has no `try/except` for domain errors. Each domain error subclasses
  a kind from `app/core/errors.py` (`NotFound`, `Conflict`, `InvalidInput`),
  and one exception handler in `app/main.py` maps kinds to status codes:
  `InstrumentNotFound` and `IngestJobNotFound` → 404, `DuplicateInstrument`
  → 409, `InputObjectNotFound` and `DuplicateInFile` → 422. A router that forgot
  another feature's error would otherwise turn it into a 500. Endpoints are
  plain `def`, except the job's event stream: an `async def`, so an open
  stream doesn't hold one of the thread pool's threads for the whole job.
- **Service: business flow and the transaction boundary.** Each write has an
  outer method that owns `with engine.begin() as conn:` (one business action =
  one transaction) and an inner method that takes the caller's `Connection` and
  never commits (`run_ingest_job` and `ingest_file` → `ingest_rows`), so another
  service can include it in its own transaction. `run_ingest_job` puts the rows
  and the job's `succeeded` status in one transaction. It raises domain errors, never `HTTPException`, so
  a CLI or batch job could reuse it.
- **Repository: SQL only.** Plain functions that take a `Connection`, run
  statements and never commit. This is the only file to change when trying
  bulk insert vs `ON CONFLICT` vs `COPY`.
- **Reader: pure parsing.** No DB and no HTTP, so it is trivial to unit-test.
- **Dependency injection.** The router gets the service through
  `Depends(get_instrument_service)`, so API tests can swap in a fake with
  `app.dependency_overrides`.

## ER diagram

[`docs/erd.mmd`](docs/erd.mmd) is a Mermaid ER diagram **generated from the
models**, never drawn by hand:

```bash
make docs        # or: .venv/bin/python -m scripts.gen_erd
```

It shows every table, the columns with their Postgres types, PK / FK / UK
markers, nullability, and relationships from foreign keys. A composite
unique key is marked UK on each of its columns, and the comment names the
constraint. `tests/unit/test_erd.py` fails if the committed file doesn't
match the models, so after a schema change the suite stays red until you
regenerate.

Ways to view it:

- **The HTML docs:** open `docs/index.html`, then the *Data model* page. It
  renders offline.
- **VS Code:** any Mermaid preview extension can open `docs/erd.mmd`.
- **A database tool reading the live schema**, such as DBeaver's ER Diagram
  tab. The `db` service doesn't publish its port, so for local use create a
  `docker-compose.override.yml`, which Compose loads automatically. Pick
  another host port if 5432 is taken:
  ```yaml
  services:
    db:
      ports: ["5432:5432"]
  ```
  Then connect to `localhost:5432` with database `lab`, user `lab`, password
  `lab`. This shows the database as it actually is; `erd.mmd` shows what the
  models say it should be. `alembic check` confirms the two agree.

## Database migrations (Alembic)

### How Alembic works

- `app/db/models/` describes the **target** schema. `alembic/env.py` sees
  every table through one `import app.db.models`.
- Each file in `alembic/versions/` is **one step** from the previous version,
  with an `upgrade()` and a `downgrade()`. The steps are chained by revision
  ids: each file's `down_revision` names its parent.
- The table **`alembic_version`** in the database records which step the
  database is at.
- **`alembic upgrade head`** applies every missing step in order. If the
  database is already at head, it does nothing, so it is safe to run on
  every start.

### Everyday workflow

```bash
# 1. Edit app/db/models/<domain>.py (a new module also needs one import in
#    app/db/models/__init__.py; tests/unit/test_db_models.py checks it)
# 2. Draft a migration. Mount the repo so the new file lands in alembic/versions/:
docker compose run --rm -v "$PWD:/code" api alembic revision --autogenerate -m "add something"
# 3. Read and fix the generated file (see below), then apply it:
docker compose run --rm -v "$PWD:/code" api alembic upgrade head
# Useful extras:
docker compose run --rm api alembic current          # where is the DB?
docker compose run --rm api alembic history          # the chain of steps
docker compose run --rm api alembic downgrade -1     # undo the last step
docker compose run --rm api alembic check            # do models and DB match?
docker compose run --rm api alembic upgrade head --sql   # print the SQL, don't run it
```

Without `-v "$PWD:/code"`, the container uses the migrations baked into the
image, so run `docker compose build` after adding one.

### Autogenerate drafts; a human reviews

Autogenerate compares the models with the **live database** and drafts the
difference as a script. It is a draft, not a decision:

- A **renamed column** shows up as *drop column + add column*. Applied
  as-is, that deletes the data. Change it to `op.alter_column(...,
  new_column_name=...)`.
- It doesn't detect everything, for example primary-key renames and some
  changes to server defaults.
- It can't know about data: a migration that changes a column's type or
  nullability may need a data step in between.

Always read the file before `upgrade head`. `alembic check` (no differences
between models and DB) is a useful last check.

Constraint names come from the naming convention on `Base.metadata`
(`app/db/base.py`). Without it, Postgres invents names, and later migrations
that drop or alter a constraint must guess them.

### Migrations on startup

`scripts/entrypoint.sh` runs `alembic upgrade head` and then `exec uvicorn`.
That's fine for one container. **In production with several replicas**, each
one would try to migrate at the same moment. Instead, run migrations once, as
a separate job (a CI/CD step or a one-off task), before rolling out the new
app version.

### Adopting Alembic on an existing database

When a database already has the tables (created by `create_all`, by hand, or
by another tool):

1. Write a baseline migration that creates the current schema, the way
   `alembic/versions/…_create_instrument_source.py` does.
2. Run `alembic stamp <baseline_revision>` against the existing database.
   This **only writes the version** into `alembic_version` and runs no DDL.
   From then on, `upgrade head` applies only the later steps.

`stamp` is only safe if the database **really** matches the baseline. For
example, iteration 1's `create_all` named the primary key
`instrument_source_pkey`, while the baseline creates `pk_instrument_source`.
After `stamp`, `alembic check` still reports a clean match (it doesn't
compare primary-key names), but a later migration that refers to
`pk_instrument_source` would fail on that database. Compare the schemas
(`\d table` in psql) before you stamp.

### Exercise: adding `payload_hash`

The second migration adds a **nullable** `payload_hash` text column.
Existing rows simply get `NULL`, and in Postgres 11+ this is a metadata-only
change: no table rewrite, instant on any table size.

To try it on a running stack: `\d instrument_source` in psql, then
`alembic downgrade -1` (the column is gone), then `alembic upgrade head`
(it's back).

Making it **NOT NULL** on a table that already has rows is different:
`ADD COLUMN payload_hash text NOT NULL` fails with
`column "payload_hash" ... contains null values`, because the existing rows
would break the constraint immediately. The usual options are:

1. **Add nullable, backfill, then tighten** (the usual choice): add the
   column as nullable, fill every row, then `ALTER COLUMN ... SET NOT NULL`.
   That can be one migration, or several if the backfill is large and must
   run in batches. For a hash, do the backfill in Python with the same
   function the app uses. Postgres's `jsonb::text` doesn't produce the same
   bytes as Python's `json.dumps(sort_keys=True)`, so hashes calculated in
   SQL wouldn't match.
2. **Add with a server default**:
   `op.add_column(..., sa.Column(..., nullable=False, server_default="..."))`.
   Every existing row gets the default. That's fine when the default is a
   real value (`status = 'active'`), but wrong when it would be a fake
   placeholder (a "hash" that isn't one).

## Tests

```bash
uv venv --python 3.12 .venv              # host python3 may be newer than 3.12
uv pip install -r requirements-dev.txt

.venv/bin/pytest tests/unit tests/api    # fast, no Docker
.venv/bin/pytest tests/integration       # needs Docker running
.venv/bin/pytest                         # everything
.venv/bin/pytest -m "not integration"    # same as the first, by marker
```

- **unit** (40): `read_jsonl()` on lines (lists of strings and fixture
  files: valid, bad lines, duplicates); `LocalFileSource` (reads lines,
  missing key, keys escaping its root refused) and the source factory; the ER diagram is in sync with the models and renders types
  correctly; every table lives in `app/db/models/` and the package imports
  every model module; the SSE wire format; pool settings from env and their
  validation; the request id on log records; finding duplicate ISINs in a
  file and the duplicate messages (first five, line numbers). No DB, no app.
- **api** (36): FastAPI `TestClient` with the service replaced by a fake
  through `dependency_overrides`. Checks status codes, bodies and the
  arguments passed to the service: `POST /ingest` (202 + `Location` + the
  background run; 422 for a missing object, a malformed key or a bad body), `GET /ingest/jobs/{id}` (200, 404, 422), the
  event stream with a fake listener (one event for a finished job, merged
  notifications, 404) and `GET /instruments/{source}/{isin}` (200, 404).
  `test_request_id.py`: every response has an `X-Request-ID`, a valid incoming
  one is reused, an invalid one replaced; the error log line and a background
  job's log line carry the response's id. `test_error_handlers.py`
  checks the domain-error handler: each kind's status, the fallback 400, the
  `{"detail": ...}` shape, and that a crash's text never reaches the client.
  No DB.
- **integration** (35): one `postgres:16` and one MinIO container per
  session (testcontainers; MinIO from the same pinned image as Compose). `alembic upgrade head` runs against it, tables are
  truncated before each test, and the real service is used: ingest → 10
  rows; again → `DuplicateInstrument` and still 10 rows; other source → 20
  rows; a duplicate inside one file inserts nothing; bad lines are skipped
  while good rows go in; reading one row back, and `InstrumentNotFound` for an
  unknown ISIN or another source; the duplicate's client message holds no raw
  database text. The inner service methods join a caller's transaction: its
  rollback undoes them, and a duplicate leaves it usable (savepoint). Ingest
  jobs: a job runs to `succeeded`, a duplicate ends `failed` with a clean
  error, a missing object creates no job, every change is notified, and NOTIFY
  is sent on commit only. The listener delivers a notification to its
  subscriber, and an end-to-end test follows a running job's stream to
  `succeeded`. File sources: the same contract tests run against
  `LocalFileSource` and `S3FileSource` on MinIO, and an ingest job reads its
  file from MinIO end to end. Plus a test that runs `downgrade base` and then
  `upgrade head`.
