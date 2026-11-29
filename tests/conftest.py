"""Shared by all test levels."""

import os
from pathlib import Path

import pytest

# Importing app.main loads Settings, which require DATABASE_URL. Unit and API
# tests never connect (the engine is created lazily), so a dummy value is
# enough; integration tests replace it with the container's real URL.
# setdefault: a DATABASE_URL already set in the shell wins.
os.environ.setdefault(
    "DATABASE_URL", "postgresql+psycopg://unused:unused@localhost:1/unused"
)

# Data files, grouped by feature (fixtures/instrument/, later fixtures/price/).
# Shared by all levels: the unit and integration tests read the same files.
FIXTURES_DIR = Path(__file__).parent / "fixtures"


@pytest.fixture
def fixture_file():
    """fixture_file("instrument/valid.jsonl") -> absolute path as str, as the service expects."""
    return lambda name: str(FIXTURES_DIR / name)
