"""GET /ingest/jobs/{job_id}: the real router with a fake service. No DB."""

from datetime import datetime, timezone
from uuid import UUID

import pytest

from app.instrument.errors import IngestJobNotFound
from app.instrument.schemas import StoredIngestJob

pytestmark = pytest.mark.api

JOB_ID = UUID("8f0c1a52-2b8e-4d55-9a57-1c6f0c1e2d3a")


def test_get_job_returns_its_state(client, fake_service):
    fake_service.result = StoredIngestJob(
        job_id=JOB_ID,
        source="VENDOR_A",
        object_key="instruments/bonds.jsonl",
        status="running",
        rows_total=100,
        rows_processed=37,
        error=None,
        created_at=datetime(2026, 11, 30, 9, 0, tzinfo=timezone.utc),
    )

    response = client.get(f"/ingest/jobs/{JOB_ID}")

    assert response.status_code == 200
    assert response.json() == {
        "job_id": str(JOB_ID),
        "source": "VENDOR_A",
        "object_key": "instruments/bonds.jsonl",
        "status": "running",
        "rows_total": 100,
        "rows_processed": 37,
        "error": None,
        "created_at": "2026-11-30T09:00:00Z",
    }
    # The path parameter arrives as a UUID, not a string.
    assert fake_service.calls == [(JOB_ID,)]


def test_unknown_job_is_404(client, fake_service):
    fake_service.error = IngestJobNotFound(JOB_ID)

    response = client.get(f"/ingest/jobs/{JOB_ID}")

    assert response.status_code == 404
    assert response.json() == {"detail": f"Ingest job not found: job_id={JOB_ID}"}


def test_malformed_job_id_is_422(client, fake_service):
    response = client.get("/ingest/jobs/not-a-uuid")

    assert response.status_code == 422
    assert fake_service.calls == []
