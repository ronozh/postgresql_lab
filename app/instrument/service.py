"""Business flow for instruments, and the transaction boundary.

No HTTP here (no status codes, no HTTPException) and no SQL (that is in the
repository). The service decides what happens and in which transaction.
"""

import logging

from sqlalchemy import Engine
from sqlalchemy.exc import IntegrityError

from app.instrument import repository
from app.instrument.errors import (
    DuplicateInstrument,
    InputFileNotFound,
    InstrumentNotFound,
)
from app.instrument.reader import read_jsonl
from app.instrument.schemas import IngestResult, StoredInstrument

log = logging.getLogger(__name__)

# Postgres SQLSTATE for unique_violation. We match on the code rather than
# the message text, which can change between versions and locales.
UNIQUE_VIOLATION = "23505"


class InstrumentService:
    # The engine is passed in, not imported: the app passes the real one,
    # integration tests pass one pointing at a throwaway container.
    def __init__(self, engine: Engine):
        self._engine = engine

    def ingest_file(self, file_path: str, source: str) -> IngestResult:
        log.info("Ingest started: file=%s source=%s", file_path, source)

        try:
            parsed = read_jsonl(file_path)
        except FileNotFoundError:
            log.error("File not found: %s", file_path)
            raise InputFileNotFound(file_path) from None

        try:
            # One business action = one transaction. begin() commits when the
            # block ends and rolls back if anything inside raises, so a single
            # duplicate rejects the whole batch.
            with self._engine.begin() as conn:
                rows_inserted = repository.insert_instruments(conn, parsed.rows, source)
        except IntegrityError as exc:
            # Only duplicates become a domain error. Any other constraint
            # failure is a bug, and should surface as one (500).
            if getattr(exc.orig, "sqlstate", None) != UNIQUE_VIOLATION:
                raise
            # By now the rollback has already happened.
            log.error("Ingest rolled back, nothing inserted: %s", exc.orig)
            raise DuplicateInstrument(str(exc.orig)) from exc

        result = IngestResult(
            lines_read=parsed.lines_read,
            rows_inserted=rows_inserted,
            lines_failed=parsed.lines_failed,
        )
        log.info("Ingest finished: %s", result.model_dump())
        return result

    def get_instrument(self, source: str, isin: str) -> StoredInstrument:
        """Raises InstrumentNotFound if there is no row for (source, isin)."""
        # connect(), not begin(): a single read has nothing to commit. The
        # connection still runs in a transaction, rolled back on close.
        with self._engine.connect() as conn:
            row = repository.get_instrument(conn, source, isin)
        if row is None:
            raise InstrumentNotFound(source, isin)
        return StoredInstrument(**row)
