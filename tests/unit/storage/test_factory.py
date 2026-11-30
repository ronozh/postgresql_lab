"""get_file_source() picks the implementation named by FILE_SOURCE."""

import pytest

from app.core.config import get_settings
from app.storage.factory import get_file_source
from app.storage.local import LocalFileSource
from app.storage.s3 import S3FileSource

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def fresh_caches():
    get_settings.cache_clear()
    get_file_source.cache_clear()
    yield
    get_file_source.cache_clear()
    get_settings.cache_clear()


def test_local_is_the_default(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCAL_FILE_ROOT", str(tmp_path))

    assert isinstance(get_file_source(), LocalFileSource)


def test_s3_when_configured(monkeypatch):
    # Building a boto3 client doesn't contact anything, so no server is needed.
    monkeypatch.setenv("FILE_SOURCE", "s3")
    monkeypatch.setenv("S3_ENDPOINT_URL", "http://localhost:9")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")

    assert isinstance(get_file_source(), S3FileSource)


def test_an_unknown_source_fails_settings_validation(monkeypatch):
    from pydantic import ValidationError

    monkeypatch.setenv("FILE_SOURCE", "ftp")

    with pytest.raises(ValidationError):
        get_settings()
