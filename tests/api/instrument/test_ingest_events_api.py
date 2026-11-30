"""GET /ingest/jobs/{job_id}/events: the SSE stream, with a fake service and
a fake listener. No DB."""

import asyncio
import json
from datetime import datetime, timezone
from uuid import UUID

import pytest

from app.instrument.errors import IngestJobNotFound
from app.instrument.router import get_listener
from app.instrument.schemas import StoredIngestJob
from app.main import app

pytestmark = pytest.mark.api

JOB_ID = UUID("8f0c1a52-2b8e-4d55-9a57-1c6f0c1e2d3a")


def job(status, rows_processed=0):
    return StoredIngestJob(
        job_id=JOB_ID,
        source="VENDOR_A",
        object_key="instruments/bonds.jsonl",
        status=status,
        rows_total=10,
        rows_processed=rows_processed,
        error=None,
        created_at=datetime(2026, 11, 30, 9, 0, tzinfo=timezone.utc),
    )


class FakeListener:
    """Stands in for app.db.listener.Listener. `pending` notifications are
    already waiting in the queue when the endpoint subscribes."""

    def __init__(self):
        self.pending = 0
        self.subscribed = []

    def subscribe(self, key):
        queue = asyncio.Queue()
        for _ in range(self.pending):
            queue.put_nowait(key)
        self.subscribed.append(key)
        return queue

    def unsubscribe(self, key, queue):
        self.subscribed.remove(key)


@pytest.fixture
def listener(client):
    fake = FakeListener()
    app.dependency_overrides[get_listener] = lambda: fake
    return fake


def events(response):
    return [json.loads(line[len("data: "):]) for line in response.iter_lines()
            if line.startswith("data: ")]


def test_finished_job_sends_one_event_and_ends(client, fake_service, listener):
    fake_service.job_states = [job("succeeded", 10)]

    with client.stream("GET", f"/ingest/jobs/{JOB_ID}/events") as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        received = events(response)

    assert [e["status"] for e in received] == ["succeeded"]
    assert listener.subscribed == []


def test_waiting_notifications_cost_one_fresh_read(client, fake_service, listener):
    # The current state first. Then the two notifications already queued are
    # handled together: one re-read covers both, and it finds the job done.
    listener.pending = 2
    fake_service.job_states = [job("queued"), job("succeeded", 10)]

    with client.stream("GET", f"/ingest/jobs/{JOB_ID}/events") as response:
        received = events(response)

    assert [(e["status"], e["rows_processed"]) for e in received] == [
        ("queued", 0), ("succeeded", 10),
    ]
    assert fake_service.calls == [(JOB_ID,), (JOB_ID,)]
    assert listener.subscribed == []


def test_unknown_job_is_404_and_unsubscribes(client, fake_service, listener):
    fake_service.error = IngestJobNotFound(JOB_ID)

    response = client.get(f"/ingest/jobs/{JOB_ID}/events")

    assert response.status_code == 404
    assert response.json() == {"detail": f"Ingest job not found: job_id={JOB_ID}"}
    assert listener.subscribed == []
