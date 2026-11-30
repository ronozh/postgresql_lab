"""The real ingest flow against PostgreSQL: service -> repository -> DB."""

import pytest
from sqlalchemy import func, select

from app.db.models import InstrumentSource
from app.instrument import repository
from app.instrument.errors import DuplicateInFile, DuplicateInstrument
from app.instrument.schemas import IngestResult

pytestmark = pytest.mark.integration


def count_rows(engine, source=None) -> int:
    query = select(func.count()).select_from(InstrumentSource)
    if source is not None:
        query = query.where(InstrumentSource.source == source)
    with engine.connect() as conn:
        return conn.execute(query).scalar_one()


def test_ingest_inserts_every_row(service, clean_engine, fixture_file):
    result = service.ingest_file(fixture_file("instrument/valid.jsonl"), "VENDOR_A")

    assert result == IngestResult(lines_read=10, rows_inserted=10, lines_failed=0)
    assert count_rows(clean_engine) == 10

    # The payload round-trips through JSONB unchanged.
    with clean_engine.connect() as conn:
        payload = conn.execute(
            select(InstrumentSource.payload).where(
                InstrumentSource.isin == "AU0000ACGB01"
            )
        ).scalar_one()
    assert payload["coupon_rate"] == 4.25
    assert payload["issuer"] == "Commonwealth of Australia"


def test_second_ingest_same_source_is_rejected_and_rolled_back(
    service, clean_engine, fixture_file
):
    service.ingest_file(fixture_file("instrument/valid.jsonl"), "VENDOR_A")

    with pytest.raises(DuplicateInstrument) as excinfo:
        service.ingest_file(fixture_file("instrument/valid.jsonl"), "VENDOR_A")

    # The message names the clashing ISINs (the client's own data), first
    # five in file order, and holds no raw database text.
    assert str(excinfo.value) == (
        "Instrument already exists for this source: source=VENDOR_A "
        "isin=AU0000ACGB01, AU0000ACGB02, AU0000ACGB03, AU0000ACGB04, AU0000ACGB05 "
        "and 5 more"
    )

    # Still exactly 10: the failed batch left nothing behind.
    assert count_rows(clean_engine) == 10


def test_a_race_past_the_check_is_still_caught_by_the_constraint(
    service, clean_engine, fixture_file, monkeypatch
):
    # Two jobs can both pass the existence check before either inserts. Make
    # the check see nothing, as the second of them would: the unique
    # constraint fires, and the result is the same domain error.
    service.ingest_file(fixture_file("instrument/valid.jsonl"), "VENDOR_A")
    monkeypatch.setattr(repository, "existing_isins", lambda conn, source, isins: [])

    with pytest.raises(DuplicateInstrument) as excinfo:
        service.ingest_file(fixture_file("instrument/valid.jsonl"), "VENDOR_A")

    # The client-facing message is clean; the raw Postgres error (constraint
    # name, SQL DETAIL) stays only in the chained cause, for logs.
    assert str(excinfo.value) == "Instrument already exists for this source: source=VENDOR_A"
    assert "uq_instrument_source_isin_source" in str(excinfo.value.__cause__)
    assert count_rows(clean_engine) == 10


def test_same_isins_from_another_source_are_separate_rows(
    service, clean_engine, fixture_file
):
    service.ingest_file(fixture_file("instrument/valid.jsonl"), "VENDOR_A")
    service.ingest_file(fixture_file("instrument/valid.jsonl"), "VENDOR_B")

    assert count_rows(clean_engine) == 20
    assert count_rows(clean_engine, "VENDOR_B") == 10


def test_duplicate_inside_one_file_inserts_nothing(
    service, clean_engine, fixture_file, monkeypatch
):
    # Rows 1 and 2 are new, row 3 repeats row 1. All-or-nothing means even
    # the two good rows are not inserted.
    def no_db_please(*args, **kwargs):
        raise AssertionError("an in-file duplicate must be found before any DB work")

    monkeypatch.setattr(repository, "existing_isins", no_db_please)
    monkeypatch.setattr(repository, "insert_instruments", no_db_please)

    with pytest.raises(DuplicateInFile, match="AU0000ACGB01 on lines 1 and 3"):
        service.ingest_file(fixture_file("instrument/duplicates.jsonl"), "VENDOR_A")

    assert count_rows(clean_engine) == 0


def test_bad_lines_are_skipped_and_good_rows_inserted(service, clean_engine, fixture_file):
    result = service.ingest_file(fixture_file("instrument/with_bad_lines.jsonl"), "VENDOR_A")

    assert result == IngestResult(lines_read=7, rows_inserted=3, lines_failed=4)
    assert count_rows(clean_engine) == 3
