"""Entry point: set up logging, create the app, include feature routers.

Endpoints are plain `def`. FastAPI runs them in a thread pool, so blocking
DB and file calls don't freeze the server.
"""

import logging
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import Engine, text

from app.core.db import get_engine, metadata
from app.core.logging import setup_logging
from app.instrument.router import router as instrument_router

# Also loads settings, so a missing DATABASE_URL stops the app at startup.
setup_logging()
log = logging.getLogger(__name__)

# TEMPORARY (stage 1 only): stage 2 replaces this with `alembic upgrade
# head`, run by the entrypoint script before uvicorn starts.
metadata.create_all(get_engine())

app = FastAPI(title="postgresql_lab")
app.include_router(instrument_router)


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
