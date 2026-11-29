"""Pydantic models: the shape of data crossing the API boundary."""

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
