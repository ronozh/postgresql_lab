"""Engine and shared MetaData: infrastructure every feature uses.

core imports nothing from features. Features import from core.
"""

from functools import lru_cache

from sqlalchemy import Engine, MetaData, create_engine

from app.core.config import get_settings

# One MetaData for the whole app. Every feature's models.py registers its
# tables here, so one object describes the complete schema (Alembic will
# compare against it in stage 2).
metadata = MetaData()


# Lazily created and cached: importing this module needs no DATABASE_URL and
# opens no connection, so unit and API tests can import the app freely.
# One engine per process, because it owns the connection pool.
# pool_pre_ping: test a pooled connection before handing it out, so a
# Postgres restart doesn't surface as a random error on the next request.
@lru_cache
def get_engine() -> Engine:
    return create_engine(get_settings().database_url, pool_pre_ping=True)
