# postgresql_lab

A minimal pipeline: `POST /ingest` reads a JSONL file of bonds and writes the
rows into PostgreSQL. It runs on FastAPI with SQLAlchemy 2.0 Core and psycopg 3,
under Docker Compose.

## 1. Start

```bash
docker compose up --build
```

The `api` service starts once Postgres passes its healthcheck, then creates the
`instrument_source` table. To log every SQL statement, set
`SQL_ECHO: "true"` in `docker-compose.yml`.

```bash
curl -s localhost:8000/health
# {"status":"ok","database":"ok"}
```

## 2. Ingest

```bash
curl -s -X POST localhost:8000/ingest \
  -H 'Content-Type: application/json' \
  -d '{"file_path": "/data/bonds.jsonl", "source": "VENDOR_A"}'
# {"lines_read":10,"rows_inserted":10,"lines_failed":0}
```

`/data` is `./data` from this repo, mounted read-only into the container.
To see the log lines: `docker compose logs -f api`.

## 3. Check the rows

```bash
docker compose exec db psql -U lab -d lab -c "
  SELECT id, isin, source,
         payload->>'name'        AS name,
         payload->>'coupon_rate' AS coupon,
         received_at
  FROM instrument_source
  ORDER BY id;"
```

`->>` extracts a JSONB field as text. `->` would return it as JSONB.

## 4. Ingest the same file again: it fails

```bash
curl -s -X POST localhost:8000/ingest \
  -H 'Content-Type: application/json' \
  -d '{"file_path": "/data/bonds.jsonl", "source": "VENDOR_A"}'
# HTTP 409
# {"detail":"duplicate key value violates unique constraint \"uq_instrument_source_isin_source\"
#  DETAIL:  Key (isin, source)=(AU0000ACGB01, VENDOR_A) already exists."}
```

Why this happens:

- The table allows one row per `(isin, source)`. All 10 pairs are already
  there, so the first row of the new batch violates the constraint.
- Postgres stops at the first violation and marks the transaction as failed.
  It reports only the first duplicate key, here `AU0000ACGB01`.
- All 10 rows were sent in one transaction (`engine.begin()`). The exception
  makes SQLAlchemy roll the whole transaction back, so **nothing** from the
  second batch is kept. The table still has exactly 10 rows. That is the
  all-or-nothing guarantee a transaction gives you.
- One side effect: identity values used by the failed insert are not given
  back (sequences ignore rollbacks), so the next successful insert has a gap
  in `id`. That is expected. Never rely on ids being contiguous.

The same file under a different source works, because `(isin, source)` is
then a new pair:

```bash
curl -s -X POST localhost:8000/ingest \
  -H 'Content-Type: application/json' \
  -d '{"file_path": "/data/bonds.jsonl", "source": "VENDOR_B"}'
# {"lines_read":10,"rows_inserted":10,"lines_failed":0}
```

## 5. Reset

```bash
docker compose down -v
```

`-v` also deletes the `pgdata` volume, so the next `up` starts with an
empty database.
