"""Pydantic models: the shape of data crossing the API boundary."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel


class IngestRequest(BaseModel):
    # A missing field is rejected with 422 before any of our code runs.
    file_path: str
    source: str


class IngestResult(BaseModel):
    # Returned by the service and sent as-is by the router. It holds plain
    # counts and nothing HTTP-specific, so a CLI could print the same object.
    lines_read: int
    rows_inserted: int
    lines_failed: int


class StoredInstrument(BaseModel):
    # One stored row, as read back. payload is the original vendor object.
    isin: str
    source: str
    payload: dict[str, Any]
    received_at: datetime


# The four states of an ingest job, as stored in ingest_job.status.
JobStatus = Literal["queued", "running", "succeeded", "failed"]


class IngestAccepted(BaseModel):
    # The 202 body: enough to find the job again.
    job_id: UUID
    status: JobStatus


class StoredIngestJob(BaseModel):
    job_id: UUID
    source: str
    file_path: str
    status: JobStatus
    # rows_total is None until the file has been parsed.
    rows_total: int | None
    rows_processed: int
    error: str | None
    created_at: datetime
