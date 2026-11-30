"""POST /ingest: the real router with a fake service. No DB.

These tests pin down the contract between router and service: given what
the service returns or raises, which status code and body does the client see?
The `client` and `fake_service` fixtures are in conftest.py.
"""

from uuid import UUID

import pytest

from app.instrument.errors import InputObjectNotFound
from app.instrument.schemas import IngestAccepted

pytestmark = pytest.mark.api

BODY = {"object_key": "instruments/bonds.jsonl", "source": "VENDOR_A"}
JOB_ID = UUID("8f0c1a52-2b8e-4d55-9a57-1c6f0c1e2d3a")


def test_ingest_accepts_job_and_runs_it_in_background(client, fake_service):
    fake_service.result = IngestAccepted(job_id=JOB_ID, status="queued")

    response = client.post("/ingest", json=BODY)

    # 202 Accepted: the work hasn't happened yet; the job says how it goes.
    assert response.status_code == 202
    assert response.json() == {"job_id": str(JOB_ID), "status": "queued"}
    assert response.headers["location"] == f"/ingest/jobs/{JOB_ID}"
    assert fake_service.calls == [("instruments/bonds.jsonl", "VENDOR_A")]
    # TestClient runs background tasks before returning, so the run is visible.
    assert fake_service.runs == [JOB_ID]


def test_missing_object_is_422_and_nothing_runs(client, fake_service):
    # 422, not 404: the URL (/ingest) exists; the body refers to missing data.
    fake_service.error = InputObjectNotFound("instruments/nope.jsonl")

    response = client.post("/ingest", json={**BODY, "object_key": "instruments/nope.jsonl"})

    assert response.status_code == 422
    assert response.json() == {"detail": "Object not found: instruments/nope.jsonl"}
    assert fake_service.runs == []


@pytest.mark.parametrize(
    "bad_key",
    ["", "/etc/passwd", "a/../b", "../secret", "instruments/..", "x" * 513],
)
def test_bad_object_key_is_422_before_the_service(client, fake_service, bad_key):
    response = client.post("/ingest", json={**BODY, "object_key": bad_key})

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "object_key"]
    assert fake_service.calls == []


@pytest.mark.parametrize("missing", ["object_key", "source"])
def test_missing_field_is_422_and_service_not_called(client, fake_service, missing):
    body = {k: v for k, v in BODY.items() if k != missing}

    response = client.post("/ingest", json=body)

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", missing]
    # Validation happens before our code runs.
    assert fake_service.calls == []
    assert fake_service.runs == []


def test_background_job_logs_carry_the_posts_request_id(client, fake_service, caplog):
    # BackgroundTasks run inside the request's context, so a job's log lines
    # can be followed from the POST to the end with one id.
    fake_service.result = IngestAccepted(job_id=JOB_ID, status="queued")

    with caplog.at_level("INFO", logger="tests.fake_service"):
        response = client.post("/ingest", json=BODY)

    [record] = [r for r in caplog.records if r.name == "tests.fake_service"]
    assert record.request_id == response.headers["x-request-id"]
