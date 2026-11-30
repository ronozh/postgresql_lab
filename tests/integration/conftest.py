"""Real PostgreSQL for integration tests, shared by every feature.

One postgres:16 container per test session (starting one takes seconds; a
test takes milliseconds). The schema is built by running the real Alembic
migrations, not create_all, so these tests also prove the migrations work.
"""

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from testcontainers.community.minio import MinioContainer
from testcontainers.postgres import PostgresContainer

from app.core.config import get_settings
from app.db.base import Base
from app.storage.local import LocalFileSource
from app.storage.s3 import make_s3_client

PROJECT_ROOT = Path(__file__).parents[2]
FIXTURES_DIR = PROJECT_ROOT / "tests" / "fixtures"
# The same pinned image as docker-compose.yml, so tests run the server the
# app runs against.
MINIO_IMAGE = "minio/minio:RELEASE.2025-04-22T22-12-26Z"
TEST_BUCKET = "test-vendor-files"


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
def fixture_files():
    """Object keys served from tests/fixtures/: "instrument/valid.jsonl"."""
    return LocalFileSource(FIXTURES_DIR)


@pytest.fixture(scope="session")
def minio():
    # One MinIO container per session, like Postgres. The ROOT_* variables are
    # what current MinIO reads; testcontainers still sets the older names.
    container = (
        MinioContainer(MINIO_IMAGE, access_key="lab", secret_key="labsecret")
        .with_env("MINIO_ROOT_USER", "lab")
        .with_env("MINIO_ROOT_PASSWORD", "labsecret")
    )
    with container:
        yield container


@pytest.fixture(scope="session")
def s3_client(minio):
    # Built by the app's own helper, so tests use the same client settings
    # (path-style addressing) as production code.
    config = minio.get_config()
    return make_s3_client(
        f"http://{config['endpoint']}",
        aws_access_key_id=config["access_key"],
        aws_secret_access_key=config["secret_key"],
        region_name="us-east-1",
    )


@pytest.fixture(scope="session")
def s3_bucket(s3_client):
    """A bucket holding every fixture file under the same key as locally."""
    s3_client.create_bucket(Bucket=TEST_BUCKET)
    for path in FIXTURES_DIR.rglob("*.jsonl"):
        s3_client.upload_file(str(path), TEST_BUCKET, path.relative_to(FIXTURES_DIR).as_posix())
    return TEST_BUCKET
