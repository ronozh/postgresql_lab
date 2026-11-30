"""POST /ingest: the real router with a fake service. No DB.

These tests pin down the contract between router and service: given what
the service returns or raises, which status code and body does the client see?
The `client` and `fake_service` fixtures are in conftest.py.
"""

import pytest

from app.instrument.errors import DuplicateInstrument, InputFileNotFound
from app.instrument.schemas import IngestResult

pytestmark = pytest.mark.api

BODY = {"file_path": "/data/bonds.jsonl", "source": "VENDOR_A"}


def test_ingest_returns_counts(client, fake_service):
    fake_service.result = IngestResult(lines_read=10, rows_inserted=10, lines_failed=0)

    response = client.post("/ingest", json=BODY)

    assert response.status_code == 200
    assert response.json() == {"lines_read": 10, "rows_inserted": 10, "lines_failed": 0}
    assert fake_service.calls == [("/data/bonds.jsonl", "VENDOR_A")]


def test_missing_file_is_404(client, fake_service):
    fake_service.error = InputFileNotFound("/data/nope.jsonl")

    response = client.post("/ingest", json={**BODY, "file_path": "/data/nope.jsonl"})

    assert response.status_code == 404
    assert response.json() == {"detail": "File not found: /data/nope.jsonl"}


def test_duplicate_is_409(client, fake_service):
    fake_service.error = DuplicateInstrument(
        "Instrument already exists for this source: source=VENDOR_A"
    )

    response = client.post("/ingest", json=BODY)

    assert response.status_code == 409
    # The domain error's message is the detail, unchanged.
    assert response.json() == {
        "detail": "Instrument already exists for this source: source=VENDOR_A"
    }


@pytest.mark.parametrize("missing", ["file_path", "source"])
def test_missing_field_is_422_and_service_not_called(client, fake_service, missing):
    body = {k: v for k, v in BODY.items() if k != missing}

    response = client.post("/ingest", json=body)

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", missing]
    # Validation happens before our code runs.
    assert fake_service.calls == []
