"""Pick the FileSource named by settings.file_source."""

from collections.abc import Callable
from functools import lru_cache

from app.core.config import Settings, get_settings
from app.storage.base import FileSource
from app.storage.local import LocalFileSource
from app.storage.s3 import S3FileSource, make_s3_client


def _local(settings: Settings) -> FileSource:
    return LocalFileSource(settings.local_file_root)


def _s3(settings: Settings) -> FileSource:
    return S3FileSource(make_s3_client(settings.s3_endpoint_url), settings.s3_bucket)


# Looked up by key, not an if/else chain (CLAUDE.md registry rule): a new
# backend is one function and one entry here.
_SOURCES: dict[str, Callable[[Settings], FileSource]] = {"local": _local, "s3": _s3}


# Cached like get_engine(): one source (and one boto3 client) per process.
@lru_cache
def get_file_source() -> FileSource:
    settings = get_settings()
    return _SOURCES[settings.file_source](settings)
