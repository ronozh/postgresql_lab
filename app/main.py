"""FastAPI app: logging setup, startup, and the two endpoints.

All endpoints are plain `def`, not `async def`. FastAPI runs sync endpoints
in a thread pool, so blocking DB and file calls don't freeze the server.
"""

import logging
import os
import sys

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.db import create_tables, engine
from app.ingest import insert_rows, read_jsonl


def setup_logging() -> None:
    # Configure once, at the root logger. Every module only calls
    # logging.getLogger(__name__) and inherits this format and level.
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        # %(name)s is the logger name, i.e. the module path ("app.ingest",
        # "sqlalchemy.engine.Engine"), so you can see where a line came from.
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        # stdout, so `docker compose logs api` shows it.
        stream=sys.stdout,
        # force=True replaces any handler someone installed before us.
        force=True,
    )

    # SQL echo: instead of create_engine(echo=True), which attaches its own
    # handler and duplicates lines, we raise SQLAlchemy's logger to INFO so its
    # SQL goes through the handler and format above.
    if os.getenv("SQL_ECHO", "false").lower() == "true":
        logging.getLogger("sqlalchemy.engine").setLevel(logging.INFO)


setup_logging()
log = logging.getLogger(__name__)

# Create the table at import time, before uvicorn accepts requests. Compose
# only starts this container once Postgres is healthy, so the DB is reachable.
# (We avoid FastAPI's lifespan hook because it requires async code.)
create_tables()
log.info("Database ready, table instrument_source exists")

app = FastAPI(title="postgresql_lab")


class IngestRequest(BaseModel):
    # Pydantic validates the body: a missing field returns 422 before our code runs.
    file_path: str
    source: str


@app.post("/ingest")
def ingest(req: IngestRequest) -> dict:
    log.info("Ingest started: file=%s source=%s", req.file_path, req.source)

    try:
        rows, lines_read, lines_failed = read_jsonl(req.file_path)
    except FileNotFoundError:
        log.error("File not found: %s", req.file_path)
        raise HTTPException(status_code=404, detail=f"File not found: {req.file_path}")

    try:
        rows_inserted = insert_rows(rows, req.source)
    except IntegrityError as exc:
        # A constraint was violated (here: a duplicate (isin, source)). The
        # transaction has already been rolled back, so return 409 Conflict
        # with Postgres's own message rather than a bare 500.
        log.error("Ingest rolled back, nothing inserted: %s", exc.orig)
        raise HTTPException(status_code=409, detail=str(exc.orig))

    result = {
        "lines_read": lines_read,
        "rows_inserted": rows_inserted,
        "lines_failed": lines_failed,
    }
    log.info("Ingest finished: %s", result)
    return result


@app.get("/health")
def health() -> dict:
    # A real round trip to Postgres. The process being up doesn't mean the
    # DB is reachable, and that is what callers usually need to know.
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        log.exception("Health check failed")
        raise HTTPException(status_code=503, detail="database unavailable")
    return {"status": "ok", "database": "ok"}
