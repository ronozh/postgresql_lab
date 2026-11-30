"""The inner service methods join the caller's transaction instead of
opening their own, so another service can combine them with its own writes
in one atomic unit (e.g. a price load that auto-creates instruments).
"""

import pytest
from sqlalchemy import func, select

from app.db.models import InstrumentSource
from app.instrument.errors import DuplicateInstrument

pytestmark = pytest.mark.integration

ROW_1 = {"isin": "AU0000TEST01", "issuer": "Test Issuer 1"}
ROW_2 = {"isin": "AU0000TEST02", "issuer": "Test Issuer 2"}


def count_rows(engine) -> int:
    with engine.connect() as conn:
        return conn.execute(select(func.count()).select_from(InstrumentSource)).scalar_one()


def test_caller_rollback_undoes_ingest_rows(service, clean_engine):
    with clean_engine.connect() as conn:
        tx = conn.begin()
        assert service.ingest_rows(conn, [ROW_1, ROW_2], "VENDOR_A") == 2
        # Visible inside the caller's transaction...
        assert service.get_instrument_in(conn, "VENDOR_A", ROW_1["isin"]).isin == ROW_1["isin"]
        tx.rollback()

    # ...and gone after the caller rolls back: ingest_rows never committed.
    assert count_rows(clean_engine) == 0


def test_caller_commit_keeps_ingest_rows(service, clean_engine):
    with clean_engine.begin() as conn:
        service.ingest_rows(conn, [ROW_1, ROW_2], "VENDOR_A")

    assert count_rows(clean_engine) == 2


def test_duplicate_in_shared_transaction_leaves_it_usable(service, clean_engine):
    with clean_engine.begin() as conn:
        service.ingest_rows(conn, [ROW_1], "VENDOR_A")

        with pytest.raises(DuplicateInstrument, match="isin=AU0000TEST01"):
            service.ingest_rows(conn, [ROW_1], "VENDOR_A")

        # Without a savepoint, Postgres would now reject every statement with
        # "current transaction is aborted". The caller can carry on instead.
        assert service.get_instrument_in(conn, "VENDOR_A", ROW_1["isin"]).isin == ROW_1["isin"]
        service.ingest_rows(conn, [ROW_2], "VENDOR_A")

    # Only the failed call was undone; the rest of the transaction committed.
    assert count_rows(clean_engine) == 2


def test_constraint_violation_in_shared_transaction_leaves_it_usable(
    service, clean_engine, monkeypatch
):
    # The race path: the existence check sees nothing, so the INSERT itself
    # violates the unique constraint. Only the savepoint keeps the caller's
    # transaction usable after that.
    from app.instrument import repository

    with clean_engine.begin() as conn:
        service.ingest_rows(conn, [ROW_1], "VENDOR_A")
        monkeypatch.setattr(repository, "existing_isins", lambda conn, source, isins: [])

        with pytest.raises(DuplicateInstrument):
            service.ingest_rows(conn, [ROW_1], "VENDOR_A")

        assert service.get_instrument_in(conn, "VENDOR_A", ROW_1["isin"]).isin == ROW_1["isin"]
        service.ingest_rows(conn, [ROW_2], "VENDOR_A")

    assert count_rows(clean_engine) == 2
