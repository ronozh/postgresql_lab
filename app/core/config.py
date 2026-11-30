"""Settings from environment variables, loaded once."""

from functools import lru_cache
from typing import Literal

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

    # Where vendor files are read from (app/storage/). "s3" in Compose (MinIO)
    # and in production; "local" (a folder) for running without MinIO.
    file_source: Literal["local", "s3"] = "local"
    # The folder object keys are resolved under when file_source is "local".
    local_file_root: str = "/data"
    # The bucket vendor files land in; keys are prefixed by kind of file
    # (instruments/..., later prices/...).
    s3_bucket: str = "vendor-files"
    # None means real AWS S3. Compose points it at MinIO. Credentials and
    # region are not settings: boto3 reads AWS_ACCESS_KEY_ID,
    # AWS_SECRET_ACCESS_KEY and AWS_DEFAULT_REGION itself.
    s3_endpoint_url: str | None = None


# Cached: the environment is read once per process, and every caller gets the
# same object. Tests can call get_settings.cache_clear() after changing env vars.
@lru_cache
def get_settings() -> Settings:
    return Settings()
