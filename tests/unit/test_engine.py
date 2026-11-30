"""Pool settings come from the environment (app/core/config.py -> app/db/engine.py).

create_engine() doesn't connect, so no database is needed: the pool object
already carries its configuration.
"""

import pytest
from pydantic import ValidationError

from app.core.config import Settings, get_settings
from app.db.engine import get_engine

pytestmark = pytest.mark.unit


@pytest.fixture
def fresh_caches():
    # Both are cached per process; clear them so this test reads its own
    # env vars, and again afterwards so no other test sees this engine.
    get_settings.cache_clear()
    get_engine.cache_clear()
    yield
    get_engine.cache_clear()
    get_settings.cache_clear()


def test_pool_settings_come_from_env(monkeypatch, fresh_caches):
    monkeypatch.setenv("DB_POOL_SIZE", "3")
    monkeypatch.setenv("DB_MAX_OVERFLOW", "4")
    monkeypatch.setenv("DB_POOL_TIMEOUT", "7.5")
    monkeypatch.setenv("DB_POOL_RECYCLE", "600")

    pool = get_engine().pool

    assert pool.size() == 3
    assert pool.timeout() == 7.5


def test_defaults_match_sqlalchemys(fresh_caches):
    pool = get_engine().pool

    assert pool.size() == 5
    assert pool.timeout() == 30


@pytest.mark.parametrize(
    ("name", "value"),
    [("DB_POOL_SIZE", "0"), ("DB_MAX_OVERFLOW", "-1"), ("DB_POOL_TIMEOUT", "0"),
     ("DB_POOL_RECYCLE", "-5")],
)
def test_nonsense_pool_settings_fail_validation(monkeypatch, name, value):
    monkeypatch.setenv(name, value)

    with pytest.raises(ValidationError):
        Settings()
