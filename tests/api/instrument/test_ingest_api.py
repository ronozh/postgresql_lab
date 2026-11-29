"""HTTP layer only: the real router with a fake service. No DB.

These tests pin down the contract between router and service: given what
the service returns or raises, which status code and body does the client see?
"""

import pytest
from fastapi.testclient import TestClient

from app.instrument.errors import DuplicateInstrument, InputFileNotFound
from app.instrument.router import get_instrument_service
from app.instrument.schemas import IngestResult
from app.main import app

pytestmark = pytest.mark.api

BODY = {"file_path": "/data/bonds.jsonl", "source": "VENDOR_A"}


class FakeService:
    """Stands in for InstrumentService: returns a fixed result or raises a
    fixed error, and records how it was called."""

    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.calls = []

    def ingest_file(self, file_path, source):
        self.calls.append((file_path, source))
        if self.error:
            raise self.error
        return self.result


@pytest.fixture
def client_with():
    """client_with(fake) -> TestClient whose /ingest uses `fake` as the service."""

    def make(fake):
        # dependency_overrides is why the router takes the service through
        # Depends(): FastAPI calls our lambda instead of get_instrument_service.
        app.dependency_overrides[get_instrument_service] = lambda: fake
        return TestClient(app)

    yield make
    # The app object is shared across tests; don't leak the fake.
    app.dependency_overrides.clear()


def test_ingest_returns_counts(client_with):
    fake = FakeService(IngestResult(lines_read=10, rows_inserted=10, lines_failed=0))

    response = client_with(fake).post("/ingest", json=BODY)

    assert response.status_code == 200
    assert response.json() == {"lines_read": 10, "rows_inserted": 10, "lines_failed": 0}
    assert fake.calls == [("/data/bonds.jsonl", "VENDOR_A")]


def test_missing_file_is_404(client_with):
    fake = FakeService(error=InputFileNotFound("/data/nope.jsonl"))

    response = client_with(fake).post("/ingest", json={**BODY, "file_path": "/data/nope.jsonl"})

    assert response.status_code == 404
    assert response.json() == {"detail": "File not found: /data/nope.jsonl"}


def test_duplicate_is_409(client_with):
    fake = FakeService(error=DuplicateInstrument("duplicate key value violates unique constraint"))

    response = client_with(fake).post("/ingest", json=BODY)

    assert response.status_code == 409
    # The service's message is passed through, so the client sees which key clashed.
    assert response.json() == {"detail": "duplicate key value violates unique constraint"}


@pytest.mark.parametrize("missing", ["file_path", "source"])
def test_missing_field_is_422_and_service_not_called(client_with, missing):
    fake = FakeService()
    body = {k: v for k, v in BODY.items() if k != missing}

    response = client_with(fake).post("/ingest", json=body)

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", missing]
    # Validation happens before our code runs.
    assert fake.calls == []
