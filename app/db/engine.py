"""The engine: one per process, created on first use."""

import logging
from functools import lru_cache

from sqlalchemy import Engine, create_engine

from app.core.config import get_settings

log = logging.getLogger(__name__)


# Lazily created and cached: importing this module needs no DATABASE_URL and
# opens no connection, so unit and API tests can import the app freely.
# One engine per process, because it owns the connection pool.
# pool_pre_ping: test a pooled connection before handing it out, so a
# Postgres restart doesn't surface as a random error on the next request.
@lru_cache
def get_engine() -> Engine:
    settings = get_settings()
    engine = create_engine(
        settings.database_url,
        pool_pre_ping=True,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_timeout=settings.db_pool_timeout,
        pool_recycle=settings.db_pool_recycle,
    )
    # Once per process: makes the effective pool visible in the logs, which
    # matters when tuning it against Postgres's max_connections.
    log.info(
        "Database pool: size=%d max_overflow=%d timeout=%ss recycle=%ss",
        settings.db_pool_size,
        settings.db_max_overflow,
        settings.db_pool_timeout,
        settings.db_pool_recycle,
    )
    return engine
