"""Pydantic models: the shape of data crossing the API boundary."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class IngestRequest(BaseModel):
    # A missing field is rejected with 422 before any of our code runs.
    # An object key in the vendor-file store ("instruments/bonds_100.jsonl"),
    # never a server path: the client can't point the API at arbitrary files.
    object_key: str = Field(min_length=1, max_length=512)
    source: str

    @field_validator("object_key")
    @classmethod
    def relative_without_dot_dot(cls, key: str) -> str:
        # Keys are relative names inside the store. The local file source
        # checks again, but a bad key should be a 422 before our code runs.
        if key.startswith("/"):
            raise ValueError("must be relative (no leading /)")
        if ".." in key.split("/"):
            raise ValueError("must not contain a '..' segment")
        return key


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
    object_key: str
    status: JobStatus
    # rows_total is None until the file has been parsed.
    rows_total: int | None
    rows_processed: int
    error: str | None
    created_at: datetime
