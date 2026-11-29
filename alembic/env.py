"""Alembic runtime: connects to the database and runs migrations.

Every Alembic command (upgrade, downgrade, revision --autogenerate, check)
runs this file.
"""

from alembic import context
from sqlalchemy import create_engine, pool

# One import puts every table on Base.metadata: app/db/models/__init__.py
# imports each model module. Autogenerate only sees tables in target_metadata;
# a table it can't see looks deleted, and it would draft a DROP TABLE.
# tests/unit/test_db_models.py guards that package, so nothing to add here
# when a table or domain is added.
import app.db.models  # noqa: F401
from app.core.config import get_settings
from app.core.logging import setup_logging
from app.db.base import Base

config = context.config

# Same logging as the API. Integration tests can set this attribute to False
# so a programmatic upgrade doesn't reconfigure pytest's log capture.
if config.attributes.get("configure_logging", True):
    setup_logging()

# The "target state": autogenerate diffs the live database against this.
target_metadata = Base.metadata

# The URL comes from the same Settings the app uses (DATABASE_URL), not from
# alembic.ini, so there is one source of truth per environment.
database_url = get_settings().database_url


def run_migrations_offline() -> None:
    """`alembic upgrade head --sql`: print the SQL instead of running it.

    Useful for reviewing exactly what a migration will do, or for handing a
    script to a DBA.
    """
    context.configure(
        url=database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    # A one-off engine with no pool: a migration run is short-lived, so
    # there is nothing to gain from keeping connections open afterwards.
    engine = create_engine(database_url, poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        # Postgres has transactional DDL: each migration runs in a
        # transaction, so a failure halfway leaves the schema as it was.
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
