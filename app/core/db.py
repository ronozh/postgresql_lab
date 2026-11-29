"""Engine and shared MetaData: infrastructure every feature uses.

core imports nothing from features. Features import from core.
"""

from functools import lru_cache

from sqlalchemy import Engine, MetaData, create_engine

from app.core.config import get_settings

# Naming convention: every constraint and index gets a predictable name
# without spelling it out. Without it, Postgres invents names
# (e.g. "instrument_source_pkey"), and migrations that later drop or alter
# a constraint have to guess them, which breaks across environments.
# column_0_N_name joins all column names, so the unique constraint on
# (isin, source) stays "uq_instrument_source_isin_source", as in iteration 1.
NAMING_CONVENTION = {
    "pk": "pk_%(table_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
}

# One MetaData for the whole app. Every feature's models.py registers its
# tables here, so one object describes the complete schema. Alembic diffs the
# database against it (see alembic/env.py).
metadata = MetaData(naming_convention=NAMING_CONVENTION)


# Lazily created and cached: importing this module needs no DATABASE_URL and
# opens no connection, so unit and API tests can import the app freely.
# One engine per process, because it owns the connection pool.
# pool_pre_ping: test a pooled connection before handing it out, so a
# Postgres restart doesn't surface as a random error on the next request.
@lru_cache
def get_engine() -> Engine:
    return create_engine(get_settings().database_url, pool_pre_ping=True)
