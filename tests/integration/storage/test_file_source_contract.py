"""One contract, two backends: LocalFileSource and S3FileSource (on MinIO)
must behave the same, so the service can't tell which one it has."""

import pytest

from app.storage.s3 import S3FileSource

pytestmark = pytest.mark.integration

KEY = "instrument/valid.jsonl"


@pytest.fixture(params=["local", "s3"])
def source(request, fixture_files, s3_client, s3_bucket):
    if request.param == "local":
        return fixture_files
    return S3FileSource(s3_client, s3_bucket)


def expected_lines(fixture_file):
    with open(fixture_file(KEY), encoding="utf-8") as f:
        return [line.rstrip("\n") for line in f]


def test_exists_for_a_stored_key(source):
    assert source.exists(KEY)


def test_does_not_exist_for_a_missing_key(source):
    assert not source.exists("instrument/missing.jsonl")


def test_open_lines_yields_the_files_lines(source, fixture_file):
    with source.open_lines(KEY) as lines:
        # Local lines keep their newline, S3's don't; the reader accepts both.
        assert [line.rstrip("\n") for line in lines] == expected_lines(fixture_file)


def test_open_lines_yields_strings(source):
    with source.open_lines(KEY) as lines:
        assert isinstance(next(iter(lines)), str)


def test_missing_key_raises_file_not_found(source):
    with pytest.raises(FileNotFoundError):
        with source.open_lines("instrument/missing.jsonl"):
            pass
