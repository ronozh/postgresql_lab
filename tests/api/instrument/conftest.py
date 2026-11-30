"""API-test fixtures for the instrument feature: the real router, a fake service."""

import logging

import pytest
from fastapi.testclient import TestClient

from app.instrument.router import get_instrument_service
from app.main import app


class FakeService:
    """Stands in for InstrumentService. Every method returns `result` or
    raises `error` (set them in the test), and records its arguments in
    `calls`, so tests can check what the router passed on."""

    def __init__(self):
        self.result = None
        self.error = None
        self.calls = []
        # Background runs are recorded apart from `calls`: they happen after
        # the response, and a test usually checks them separately.
        self.runs = []
        self.job_states = []

    def _answer(self, *args):
        self.calls.append(args)
        if self.error:
            raise self.error
        return self.result

    def ingest_file(self, object_key, source):
        return self._answer(object_key, source)

    def get_instrument(self, source, isin):
        return self._answer(source, isin)

    def create_job(self, object_key, source):
        return self._answer(object_key, source)

    def get_job(self, job_id):
        # job_states: successive answers, for a job that changes between reads.
        if self.job_states:
            self.calls.append((job_id,))
            return self.job_states.pop(0)
        return self._answer(job_id)

    def run_ingest_job(self, job_id):
        self.runs.append(job_id)
        # Logs like the real job does, so a test can check which request id
        # a background task's log lines carry.
        logging.getLogger("tests.fake_service").info("Fake job ran: job_id=%s", job_id)


@pytest.fixture
def fake_service():
    return FakeService()


@pytest.fixture
def client(fake_service):
    # dependency_overrides is why the router takes the service through
    # Depends(): FastAPI calls our lambda instead of get_instrument_service.
    app.dependency_overrides[get_instrument_service] = lambda: fake_service
    yield TestClient(app)
    # The app object is shared across tests; don't leak the fake.
    app.dependency_overrides.clear()
