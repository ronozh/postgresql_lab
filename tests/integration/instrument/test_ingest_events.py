"""The whole live path: a job runs while a client follows its SSE stream.
Real app (lifespan starts the listener), real service, real PostgreSQL."""

import json
import threading

import pytest
from fastapi.testclient import TestClient

from app.instrument.router import get_instrument_service
from app.instrument.service import InstrumentService
from app.main import app

pytestmark = pytest.mark.integration


def test_stream_follows_a_running_job_to_succeeded(clean_engine, fixture_files):
    # Slow enough (10 rows x 0.1 s) that the stream sees the job move.
    service = InstrumentService(clean_engine, fixture_files, delay_per_row=0.1)
    app.dependency_overrides[get_instrument_service] = lambda: service
    accepted = service.create_job("instrument/valid.jsonl", "VENDOR_A")
    try:
        # `with` runs the lifespan, so the real listener connects.
        with TestClient(app) as client:
            client.portal.call(app.state.listener.wait_listening)
            # TestClient.stream returns only once the response is complete, so
            # the job must already be running in another thread, as it would
            # be in a background task.
            worker = threading.Thread(target=service.run_ingest_job, args=(accepted.job_id,))
            worker.start()
            with client.stream("GET", f"/ingest/jobs/{accepted.job_id}/events") as response:
                assert response.headers["content-type"].startswith("text/event-stream")
                received = [json.loads(line[len("data: "):])
                            for line in response.iter_lines() if line.startswith("data: ")]
            worker.join()
    finally:
        app.dependency_overrides.clear()

    # The stream ends by itself once the job is done.
    assert received[-1]["status"] == "succeeded"
    assert received[-1]["rows_processed"] == 10
    # It saw the job in progress, not just the end...
    assert any(e["status"] == "running" for e in received)
    # ...and progress only moves forward: notifications may be merged, never reordered.
    progress = [e["rows_processed"] for e in received]
    assert progress == sorted(progress)
