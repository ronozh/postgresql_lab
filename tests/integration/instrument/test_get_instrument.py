"""Reading one stored instrument back: service -> repository -> PostgreSQL."""

from datetime import datetime

import pytest

from app.instrument.errors import InstrumentNotFound

pytestmark = pytest.mark.integration


def test_get_instrument_returns_the_stored_row(service, fixture_file):
    service.ingest_file(fixture_file("instrument/valid.jsonl"), "VENDOR_A")

    found = service.get_instrument("VENDOR_A", "AU0000ACGB03")

    assert found.isin == "AU0000ACGB03"
    assert found.source == "VENDOR_A"
    # The payload is the original object from the file, unchanged.
    assert found.payload == {
        "isin": "AU0000ACGB03",
        "name": "ACGB 2.75% 21-Nov-2028",
        "currency": "AUD",
        "coupon_rate": 2.75,
        "maturity_date": "2028-11-21",
        "issuer": "Commonwealth of Australia",
    }
    # Filled in by the database (server_default now()), timezone-aware.
    assert isinstance(found.received_at, datetime)
    assert found.received_at.tzinfo is not None


def test_get_instrument_is_scoped_to_its_source(service, fixture_file):
    # The ISIN exists, but only for VENDOR_A: (source, isin) is the key.
    service.ingest_file(fixture_file("instrument/valid.jsonl"), "VENDOR_A")

    with pytest.raises(InstrumentNotFound):
        service.get_instrument("VENDOR_B", "AU0000ACGB03")


def test_missing_instrument_raises_not_found(service):
    with pytest.raises(InstrumentNotFound, match="isin=AU0000XXXX99"):
        service.get_instrument("VENDOR_A", "AU0000XXXX99")
