"""HTTP only: parse the request, call the service, return the result.

No try/except for domain errors: they propagate to the one handler in
app/main.py, which owns the status codes. Nothing here knows about SQL or
files.
"""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.db.engine import get_engine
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
    return service.ingest_file(req.file_path, req.source)


@router.get("/instruments/{source}/{isin}", response_model=StoredInstrument)
def get_instrument(
    source: str,
    isin: str,
    service: Annotated[InstrumentService, Depends(get_instrument_service)],
) -> StoredInstrument:
    return service.get_instrument(source, isin)
