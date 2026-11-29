"""HTTP only: parse the request, call the service, map domain errors to
status codes. Nothing here knows about SQL or files.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.db.engine import get_engine
from app.instrument.errors import (
    DuplicateInstrument,
    InputFileNotFound,
    InstrumentNotFound,
)
from app.instrument.schemas import IngestRequest, IngestResult, StoredInstrument
from app.instrument.service import InstrumentService

router = APIRouter(tags=["instrument"])


# The service comes in through Depends rather than being built inside the
# endpoint, so API tests can swap in a fake with app.dependency_overrides
# and run without a database.
def get_instrument_service() -> InstrumentService:
    return InstrumentService(get_engine())


@router.post("/ingest", response_model=IngestResult)
def ingest(
    req: IngestRequest,
    service: Annotated[InstrumentService, Depends(get_instrument_service)],
) -> IngestResult:
    try:
        return service.ingest_file(req.file_path, req.source)
    except InputFileNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except DuplicateInstrument as exc:
        # 409 Conflict: the request is valid, but it clashes with data
        # already stored.
        raise HTTPException(status_code=409, detail=str(exc))


@router.get("/instruments/{source}/{isin}", response_model=StoredInstrument)
def get_instrument(
    source: str,
    isin: str,
    service: Annotated[InstrumentService, Depends(get_instrument_service)],
) -> StoredInstrument:
    try:
        return service.get_instrument(source, isin)
    except InstrumentNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc))
