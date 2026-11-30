"""LocalFileSource: object keys resolved under one root folder. No DB.

The same behaviour contract as S3FileSource is tested against both in
tests/integration/storage/; these are the local-only rules, mainly that a
key can never reach outside the root.
"""

import pytest

from app.storage.local import LocalFileSource

pytestmark = pytest.mark.unit


@pytest.fixture
def source(tmp_path):
    (tmp_path / "instruments").mkdir()
    (tmp_path / "instruments" / "a.jsonl").write_text('{"isin": "X1"}\n{"isin": "X2"}\n')
    (tmp_path.parent / "secret.txt").write_text("outside the root")
    return LocalFileSource(tmp_path)


def test_reads_the_lines_of_a_key(source):
    with source.open_lines("instruments/a.jsonl") as lines:
        assert [line.rstrip("\n") for line in lines] == ['{"isin": "X1"}', '{"isin": "X2"}']


def test_exists(source):
    assert source.exists("instruments/a.jsonl")
    assert not source.exists("instruments/missing.jsonl")


def test_missing_key_raises_file_not_found(source):
    with pytest.raises(FileNotFoundError):
        with source.open_lines("instruments/missing.jsonl"):
            pass


@pytest.mark.parametrize("key", ["../secret.txt", "instruments/../../secret.txt", "/etc/passwd"])
def test_keys_escaping_the_root_are_refused(source, key):
    # The request schema already rejects these with a 422; this is the second
    # guard, in case a key reaches the source some other way.
    with pytest.raises(ValueError, match="outside"):
        source.exists(key)
    with pytest.raises(ValueError, match="outside"):
        with source.open_lines(key):
            pass
