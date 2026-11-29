"""Real PostgreSQL for integration tests.

One postgres:16 container per test session (starting one takes seconds; a
test takes milliseconds). The schema is built by running the real Alembic
migrations, not create_all, so these tests also prove the migrations work.
"""

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from testcontainers.postgres import PostgresContainer

from app.core.config import get_settings
from app.core.db import Base
from app.instrument.service import InstrumentService

PROJECT_ROOT = Path(__file__).parents[2]


@pytest.fixture(scope="session")
def postgres_url():
    # Same major version as docker-compose.yml. driver="psycopg" makes the URL
    # postgresql+psycopg://..., matching the app's driver.
    with PostgresContainer("postgres:16", driver="psycopg") as pg:
        yield pg.get_connection_url()
    # Leaving the `with` block stops and removes the container.


@pytest.fixture(scope="session")
def alembic_config(postgres_url):
    """Alembic config pointing at the test container."""
    # alembic/env.py reads DATABASE_URL through Settings, exactly as in
    # production. So point the env var at the container and clear the
    # Settings cache, which still holds the dummy URL from tests/conftest.py.
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("DATABASE_URL", postgres_url)
        get_settings.cache_clear()

        cfg = Config(str(PROJECT_ROOT / "alembic.ini"))
        # Don't let env.py call setup_logging(): it would replace pytest's
        # log-capture handlers.
        cfg.attributes["configure_logging"] = False
        yield cfg

    get_settings.cache_clear()


@pytest.fixture(scope="session")
def engine(postgres_url, alembic_config):
    # Migrate once for the whole session: the same command the container
    # runs on startup.
    command.upgrade(alembic_config, "head")

    engine = create_engine(postgres_url)
    yield engine
    engine.dispose()


@pytest.fixture
def clean_engine(engine):
    """The session engine, with every table emptied before the test.

    Truncating *before* (not after) means a test that crashed half-way can't
    leave rows behind for the next one. RESTART IDENTITY resets ids, so tests
    see the same ids whatever order they run in. Tables come from the shared
    MetaData (Base.metadata), so new features are covered automatically.
    """
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    return engine


@pytest.fixture
def service(clean_engine):
    # The real service, wired to the test database instead of the app's engine.
    return InstrumentService(clean_engine)
