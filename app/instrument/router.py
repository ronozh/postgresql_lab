"""HTTP only: parse the request, call the service, return the result.

No try/except for domain errors: they propagate to the one handler in
app/main.py, which owns the status codes. Nothing here knows about SQL or
files.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Response, status

from app.core.config import get_settings
from app.db.engine import get_engine
from app.instrument.schemas import (
    IngestAccepted,
    IngestRequest,
    StoredIngestJob,
    StoredInstrument,
)
from app.instrument.service import InstrumentService

router = APIRouter(tags=["instrument"])


# The service comes in through Depends rather than being built inside the
# endpoint, so API tests can swap in a fake with app.dependency_overrides
# and run without a database.
def get_instrument_service() -> InstrumentService:
    return InstrumentService(
        get_engine(), get_settings().ingest_simulated_delay_per_row_seconds
    )


@router.post("/ingest", status_code=status.HTTP_202_ACCEPTED, response_model=IngestAccepted)
def ingest(
    req: IngestRequest,
    response: Response,
    background_tasks: BackgroundTasks,
    service: Annotated[InstrumentService, Depends(get_instrument_service)],
) -> IngestAccepted:
    # 202 Accepted: the job is recorded, the work happens after the response.
    accepted = service.create_job(req.file_path, req.source)
    # BackgroundTasks runs it in this process once the response is sent. It
    # only dispatches: the service does the work and records every outcome.
    background_tasks.add_task(service.run_ingest_job, accepted.job_id)
    response.headers["Location"] = f"/ingest/jobs/{accepted.job_id}"
    return accepted


@router.get("/ingest/jobs/{job_id}", response_model=StoredIngestJob)
def get_ingest_job(
    job_id: UUID,
    service: Annotated[InstrumentService, Depends(get_instrument_service)],
) -> StoredIngestJob:
    return service.get_job(job_id)


@router.get("/instruments/{source}/{isin}", response_model=StoredInstrument)
def get_instrument(
    source: str,
    isin: str,
    service: Annotated[InstrumentService, Depends(get_instrument_service)],
) -> StoredInstrument:
    return service.get_instrument(source, isin)
