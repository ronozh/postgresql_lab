"""The duplicate policy, the pure parts: finding repeated ISINs in a file and
the client-facing messages. No DB.

Policy: a file is loaded completely or not at all. A repeated ISIN inside
the file, or one already stored for the source, rejects the whole file.
"""

import pytest

from app.instrument.errors import DuplicateInFile, DuplicateInstrument
from app.instrument.reader import find_duplicate_isins, read_jsonl

pytestmark = pytest.mark.unit


def read(fixture_file, name):
    with open(fixture_file(name), encoding="utf-8") as f:
        return read_jsonl(f)


def test_reader_records_the_line_number_of_each_row(fixture_file):
    # Fixture: valid lines 1, 3 and 9; the rest are blank or rejected.
    result = read(fixture_file, "instrument/with_bad_lines.jsonl")

    assert result.row_lines == [1, 3, 9]


def test_repeated_isin_is_reported_with_its_lines(fixture_file):
    result = read(fixture_file, "instrument/duplicates.jsonl")

    assert find_duplicate_isins(result) == {"AU0000ACGB01": [1, 3]}


def test_no_duplicates_is_an_empty_result(fixture_file):
    assert find_duplicate_isins(read(fixture_file, "instrument/valid.jsonl")) == {}


def test_in_file_message_names_the_isin_and_lines():
    assert str(DuplicateInFile({"AU0000ACGB01": [1, 3]})) == (
        "Duplicate ISIN in file: AU0000ACGB01 on lines 1 and 3"
    )
    assert str(DuplicateInFile({"AU0000ACGB01": [1, 3, 7]})) == (
        "Duplicate ISIN in file: AU0000ACGB01 on lines 1, 3 and 7"
    )


def test_in_file_message_shows_the_first_five_clashes():
    clashes = {f"ISIN{i}": [i, i + 100] for i in range(1, 8)}

    message = str(DuplicateInFile(clashes))

    assert message == (
        "Duplicate ISIN in file: ISIN1 on lines 1 and 101; ISIN2 on lines 2 and 102; "
        "ISIN3 on lines 3 and 103; ISIN4 on lines 4 and 104; ISIN5 on lines 5 and 105; "
        "and 2 more"
    )


def test_stored_clash_message_names_the_first_five_isins():
    isins = [f"AU0000ACGB{i:02d}" for i in range(1, 11)]

    assert str(DuplicateInstrument("VENDOR_A", isins)) == (
        "Instrument already exists for this source: source=VENDOR_A "
        "isin=AU0000ACGB01, AU0000ACGB02, AU0000ACGB03, AU0000ACGB04, AU0000ACGB05 "
        "and 5 more"
    )


def test_stored_clash_message_without_isins_for_the_race_path():
    # Two jobs racing between the check and the insert: the database's
    # unique constraint catches it, and we can't name the ISIN cleanly.
    assert str(DuplicateInstrument("VENDOR_A")) == (
        "Instrument already exists for this source: source=VENDOR_A"
    )


def test_in_file_duplicate_is_invalid_input():
    # A 422-kind error: the file itself is wrong, nothing clashes with stored data.
    from app.core.errors import InvalidInput

    assert isinstance(DuplicateInFile({"X": [1, 2]}), InvalidInput)
