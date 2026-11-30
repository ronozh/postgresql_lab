"""Integration fixtures for the instrument feature.

The database fixtures (container, migrations, clean_engine) are shared and
live in tests/integration/conftest.py.
"""

import pytest

from app.instrument.service import InstrumentService


@pytest.fixture
def service(clean_engine, fixture_files):
    # The real service, wired to the test database instead of the app's
    # engine, reading object keys from tests/fixtures/ ("instrument/valid.jsonl").
    return InstrumentService(clean_engine, fixture_files)
