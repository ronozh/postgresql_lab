"""HTTP only: parse the request, call the service, return the result.

No try/except for domain errors: they propagate to the one handler in
app/main.py, which owns the status codes. Nothing here knows about SQL or
files.
"""

import asyncio
from collections.abc import AsyncIterator
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from app.core.config import get_settings
from app.core.sse import KEEPALIVE, format_event
from app.db.engine import get_engine
from app.db.listener import CLOSED, Listener
from app.instrument.schemas import (
    IngestAccepted,
    IngestRequest,
    StoredIngestJob,
    StoredInstrument,
)
from app.instrument.service import InstrumentService
from app.storage.factory import get_file_source

router = APIRouter(tags=["instrument"])

# A stream ends once its job reaches one of these.
FINISHED = {"succeeded", "failed"}
# Send a comment this often on a quiet stream, so proxies keep it open.
KEEPALIVE_SECONDS = 15


# The service comes in through Depends rather than being built inside the
# endpoint, so API tests can swap in a fake with app.dependency_overrides
# and run without a database.
def get_instrument_service() -> InstrumentService:
    return InstrumentService(
        get_engine(),
        get_file_source(),
        get_settings().ingest_simulated_delay_per_row_seconds,
    )


@router.post("/ingest", status_code=status.HTTP_202_ACCEPTED, response_model=IngestAccepted)
def ingest(
    req: IngestRequest,
    response: Response,
    background_tasks: BackgroundTasks,
    service: Annotated[InstrumentService, Depends(get_instrument_service)],
) -> IngestAccepted:
    # 202 Accepted: the job is recorded, the work happens after the response.
    accepted = service.create_job(req.object_key, req.source)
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


# The process's one LISTEN connection, started in the lifespan (app/main.py).
def get_listener(request: Request) -> Listener:
    return request.app.state.listener


@router.get("/ingest/jobs/{job_id}/events")
async def ingest_job_events(
    job_id: UUID,
    service: Annotated[InstrumentService, Depends(get_instrument_service)],
    listener: Annotated[Listener, Depends(get_listener)],
) -> StreamingResponse:
    """The job's state as Server-Sent Events, until it succeeds or fails."""
    # async def: the one exception to the project's sync endpoints. A stream
    # stays open for the whole job; a sync generator would hold one of the
    # thread pool's 40 threads per open browser tab. Async, a waiting stream
    # costs only a queue. The sync service still runs in the thread pool.
    key = str(job_id)
    # Subscribe FIRST, then read: a change committed between the two is then
    # still queued. Reading first could miss it and leave the page stale.
    queue = listener.subscribe(key)
    try:
        job = await run_in_threadpool(service.get_job, job_id)  # 404 if unknown
    except BaseException:
        listener.unsubscribe(key, queue)
        raise

    async def events() -> AsyncIterator[str]:
        nonlocal job
        try:
            yield format_event(job.model_dump_json())
            while job.status not in FINISHED:
                try:
                    item = await asyncio.wait_for(queue.get(), KEEPALIVE_SECONDS)
                except TimeoutError:
                    yield KEEPALIVE
                    continue
                # Several notifications may be waiting; one fresh read
                # covers them all.
                while not queue.empty() and item is not CLOSED:
                    item = queue.get_nowait()
                if item is CLOSED:
                    return
                job = await run_in_threadpool(service.get_job, job_id)
                yield format_event(job.model_dump_json())
        finally:
            listener.unsubscribe(key, queue)

    # X-Accel-Buffering: no tells nginx to pass events through at once
    # instead of buffering the response.
    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/instruments/{source}/{isin}", response_model=StoredInstrument)
def get_instrument(
    source: str,
    isin: str,
    service: Annotated[InstrumentService, Depends(get_instrument_service)],
) -> StoredInstrument:
    return service.get_instrument(source, isin)
