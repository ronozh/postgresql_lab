"""read_jsonl() on fixture files. No DB, no app."""

import pytest

from app.instrument.reader import read_jsonl

pytestmark = pytest.mark.unit


def test_valid_file_returns_every_line_as_a_row(fixture_file):
    result = read_jsonl(fixture_file("instrument/valid.jsonl"))

    assert result.lines_read == 10
    assert len(result.rows) == 10
    assert result.lines_failed == 0
    # Rows are the parsed objects, unchanged: the payload column stores them as-is.
    assert result.rows[0]["isin"] == "AU0000ACGB01"
    assert result.rows[0]["coupon_rate"] == 4.25


def test_bad_lines_are_counted_and_skipped(fixture_file):
    # Fixture, by line number:
    #   1 valid | 2 blank | 3 valid | 4 invalid JSON | 5 object without isin
    #   6 JSON array | 7 empty isin | 8 whitespace only | 9 valid
    result = read_jsonl(fixture_file("instrument/with_bad_lines.jsonl"))

    # Blank and whitespace-only lines are not data, so they are not counted.
    assert result.lines_read == 7
    assert [r["isin"] for r in result.rows] == [
        "AU0000ACGB01",
        "AU0000ACGB02",
        "AU0000ACGB04",
    ]
    assert result.failed_lines == [4, 5, 6, 7]
    assert result.lines_failed == 4


def test_reader_parses_duplicates_without_judging_them(fixture_file):
    # The reader parses; whether an ISIN may appear twice is the duplicate
    # policy's business (find_duplicate_isins, the service), tested in
    # test_duplicates.py and at the integration level.
    result = read_jsonl(fixture_file("instrument/duplicates.jsonl"))

    assert result.lines_read == 3
    assert len(result.rows) == 3
    assert result.lines_failed == 0


def test_empty_file(tmp_path):
    path = tmp_path / "empty.jsonl"
    path.write_text("")

    result = read_jsonl(str(path))

    assert (result.lines_read, result.rows, result.failed_lines) == (0, [], [])


def test_missing_file_raises_file_not_found(tmp_path):
    # The reader raises the built-in error; the service turns it into the
    # domain error InputFileNotFound.
    with pytest.raises(FileNotFoundError):
        read_jsonl(str(tmp_path / "does_not_exist.jsonl"))
