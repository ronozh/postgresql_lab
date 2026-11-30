"""GET /instruments/{source}/{isin}: the real router with a fake service. No DB.

The `client` and `fake_service` fixtures are in conftest.py.
"""

from datetime import datetime, timezone

import pytest

from app.instrument.errors import InstrumentNotFound
from app.instrument.schemas import StoredInstrument

pytestmark = pytest.mark.api

PAYLOAD = {"isin": "AU0000ACGB01", "name": "ACGB 4.25% 21-Apr-2026", "coupon_rate": 4.25}


def test_get_instrument_returns_stored_row(client, fake_service):
    fake_service.result = StoredInstrument(
        isin="AU0000ACGB01",
        source="VENDOR_A",
        payload=PAYLOAD,
        received_at=datetime(2026, 11, 29, 9, 0, tzinfo=timezone.utc),
    )

    response = client.get("/instruments/VENDOR_A/AU0000ACGB01")

    assert response.status_code == 200
    assert response.json() == {
        "isin": "AU0000ACGB01",
        "source": "VENDOR_A",
        "payload": PAYLOAD,
        "received_at": "2026-11-29T09:00:00Z",
    }
    # Path order is /{source}/{isin}; the service takes (source, isin).
    assert fake_service.calls == [("VENDOR_A", "AU0000ACGB01")]


def test_unknown_instrument_is_404(client, fake_service):
    fake_service.error = InstrumentNotFound("VENDOR_A", "AU0000XXXX99")

    response = client.get("/instruments/VENDOR_A/AU0000XXXX99")

    assert response.status_code == 404
    # Assert the body, not just the status: before the route exists, FastAPI
    # already answers 404 {"detail": "Not Found"}, and a status-only check
    # would pass for the wrong reason.
    assert response.json() == {
        "detail": "Instrument not found: source=VENDOR_A isin=AU0000XXXX99"
    }


def test_domain_error_log_line_carries_the_responses_request_id(client, fake_service, caplog):
    fake_service.error = InstrumentNotFound("VENDOR_A", "AU0000XXXX99")

    with caplog.at_level("WARNING", logger="app.main"):
        response = client.get("/instruments/VENDOR_A/AU0000XXXX99")

    [record] = [r for r in caplog.records if r.name == "app.main"]
    assert record.request_id == response.headers["x-request-id"]
