"""Settings from environment variables, loaded once."""

from functools import lru_cache

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # Env var names are matched case-insensitively: DATABASE_URL -> database_url.
    # No default for database_url, so a missing value is a validation error at
    # startup, not a confusing connection error on the first request.
    database_url: str
    log_level: str = "INFO"
    # pydantic parses "true"/"false"/"1"/"0" for us.
    sql_echo: bool = False


# Cached: the environment is read once per process, and every caller gets the
# same object. Tests can call get_settings.cache_clear() after changing env vars.
@lru_cache
def get_settings() -> Settings:
    return Settings()
