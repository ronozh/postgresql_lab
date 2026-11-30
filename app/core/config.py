"""Settings from environment variables, loaded once."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # Env var names are matched case-insensitively: DATABASE_URL -> database_url.
    # No default for database_url, so a missing value is a validation error at
    # startup, not a confusing connection error on the first request.
    database_url: str
    log_level: str = "INFO"
    # pydantic parses "true"/"false"/"1"/"0" for us.
    sql_echo: bool = False
    # Demo only: wait this long per row while an ingest job processes it, so
    # the progress bar has something to show. 0 (the default) in tests.
    ingest_simulated_delay_per_row_seconds: float = 0.0

    # Connection pool, per worker process. Defaults are SQLAlchemy's own,
    # made visible so they can be tuned with env vars instead of code.
    # Connections kept open in the pool.
    db_pool_size: int = Field(default=5, ge=1)
    # Extra connections allowed under load, closed again when returned.
    db_max_overflow: int = Field(default=10, ge=0)
    # Seconds a request waits for a free connection before failing.
    db_pool_timeout: float = Field(default=30, gt=0)
    # Seconds after which a pooled connection is replaced, so none outlives
    # a server or proxy idle timeout. -1 means never.
    db_pool_recycle: int = Field(default=1800, ge=-1)


# Cached: the environment is read once per process, and every caller gets the
# same object. Tests can call get_settings.cache_clear() after changing env vars.
@lru_cache
def get_settings() -> Settings:
    return Settings()
