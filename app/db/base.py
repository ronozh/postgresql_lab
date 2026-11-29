"""Declarative Base and the naming convention for every table."""

from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase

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


class Base(DeclarativeBase):
    """Parent of every model class.

    Subclasses register their tables on Base.metadata: one MetaData for the
    whole app, so one object describes the complete schema. Alembic diffs the
    database against it (see alembic/env.py).

    Declarative classes are only used to *define* tables. Repositories still
    run Core-style statements (insert(Model), select(Model.col)) on a
    Connection; we don't use the ORM Session or unit of work.
    """

    metadata = MetaData(naming_convention=NAMING_CONVENTION)
