"""Entry point: set up logging, create the app, include feature routers, map
domain errors to status codes.

Endpoints are plain `def`. FastAPI runs them in a thread pool, so blocking
DB and file calls don't freeze the server.
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import Engine, text

from app.core.config import get_settings
from app.core.errors import Conflict, DomainError, InvalidInput, NotFound
from app.core.logging import setup_logging
from app.core.request_id import RequestIdMiddleware
from app.db.engine import get_engine
from app.db.listener import Listener
from app.instrument.repository import INGEST_JOB_CHANNEL
from app.instrument.router import router as instrument_router

# Also loads settings, so a missing DATABASE_URL stops the app at startup.
setup_logging()
log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # One LISTEN connection per worker process, shared by all its open
    # streams. It connects in the background: start-up doesn't wait for it.
    listener = Listener(get_settings().database_url, INGEST_JOB_CHANNEL)
    await listener.start()
    app.state.listener = listener
    yield
    await listener.stop()


# No schema work here: Alembic owns the schema. scripts/entrypoint.sh runs
# `alembic upgrade head` before uvicorn starts.
app = FastAPI(title="postgresql_lab", lifespan=lifespan)
app.include_router(instrument_router)
# Outermost of our middleware: every response and log line of a request
# (its background task included) carries the same id.
app.add_middleware(RequestIdMiddleware)

# The one place that turns business errors into status codes. Order matters:
# the first kind the error is an instance of wins, so list the most specific
# first if kinds ever subclass each other.
STATUS_BY_KIND: dict[type[DomainError], int] = {
    NotFound: 404,
    Conflict: 409,
    InvalidInput: 422,
}


@app.exception_handler(DomainError)
def domain_error_handler(request: Request, exc: DomainError) -> JSONResponse:
    # A bare DomainError has no kind: still the client's fault, so 400, not 500.
    status = next(
        (code for kind, code in STATUS_BY_KIND.items() if isinstance(exc, kind)), 400
    )
    # WARNING, not ERROR: a 4xx is the client's problem, not a crash.
    log.warning(
        "%s %s -> %d %s: %s",
        request.method, request.url.path, status, type(exc).__name__, exc,
    )
    # Same {"detail": ...} shape as HTTPException, so clients see no change.
    return JSONResponse(status_code=status, content={"detail": str(exc)})


# Lives here rather than in a feature: it checks the app's infrastructure,
# not any business data.
@app.get("/health")
def health(engine: Annotated[Engine, Depends(get_engine)]) -> dict:
    # A real round trip to Postgres. The process being up doesn't mean the
    # DB is reachable, and that is what callers usually need to know.
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        log.exception("Health check failed")
        raise HTTPException(status_code=503, detail="database unavailable")
    return {"status": "ok", "database": "ok"}
