"""GET /instruments/{source}/{isin}: the real router with a fake service. No DB."""

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.instrument.errors import InstrumentNotFound
from app.instrument.router import get_instrument_service
from app.instrument.schemas import StoredInstrument
from app.main import app

pytestmark = pytest.mark.api

PAYLOAD = {"isin": "AU0000ACGB01", "name": "ACGB 4.25% 21-Apr-2026", "coupon_rate": 4.25}


class FakeService:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.calls = []

    def get_instrument(self, source, isin):
        self.calls.append((source, isin))
        if self.error:
            raise self.error
        return self.result


@pytest.fixture
def client_with():
    def make(fake):
        app.dependency_overrides[get_instrument_service] = lambda: fake
        return TestClient(app)

    yield make
    app.dependency_overrides.clear()


def test_get_instrument_returns_stored_row(client_with):
    fake = FakeService(
        StoredInstrument(
            isin="AU0000ACGB01",
            source="VENDOR_A",
            payload=PAYLOAD,
            received_at=datetime(2026, 11, 29, 9, 0, tzinfo=timezone.utc),
        )
    )

    response = client_with(fake).get("/instruments/VENDOR_A/AU0000ACGB01")

    assert response.status_code == 200
    assert response.json() == {
        "isin": "AU0000ACGB01",
        "source": "VENDOR_A",
        "payload": PAYLOAD,
        "received_at": "2026-11-29T09:00:00Z",
    }
    # Path order is /{source}/{isin}; the service takes (source, isin).
    assert fake.calls == [("VENDOR_A", "AU0000ACGB01")]


def test_unknown_instrument_is_404(client_with):
    fake = FakeService(error=InstrumentNotFound("VENDOR_A", "AU0000XXXX99"))

    response = client_with(fake).get("/instruments/VENDOR_A/AU0000XXXX99")

    assert response.status_code == 404
    # Assert the body, not just the status: before the route exists, FastAPI
    # already answers 404 {"detail": "Not Found"}, and a status-only check
    # would pass for the wrong reason.
    assert response.json() == {
        "detail": "Instrument not found: source=VENDOR_A isin=AU0000XXXX99"
    }
