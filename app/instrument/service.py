"""Business flow for instruments, and the transaction boundary.

No HTTP here (no status codes, no HTTPException) and no SQL (that is in the
repository). The service decides what happens and in which transaction.

Each action comes in two forms. The outer method (ingest_file,
get_instrument) owns the transaction: it borrows a connection from the
engine, and commits or rolls back. The inner method (ingest_rows,
get_instrument_in) takes the caller's Connection and never commits, so
another service can combine it with its own writes in one transaction.
"""

import logging

from sqlalchemy import Connection, Engine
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
    # integration tests pass one pointing at a throwaway container. Only the
    # outer methods use it; the inner ones work on the caller's connection.
    def __init__(self, engine: Engine):
        self._engine = engine

    def ingest_file(self, file_path: str, source: str) -> IngestResult:
        log.info("Ingest started: file=%s source=%s", file_path, source)

        # Read and parse before opening the transaction, so a slow file
        # doesn't hold a pooled connection and an open transaction.
        try:
            parsed = read_jsonl(file_path)
        except FileNotFoundError:
            log.error("File not found: %s", file_path)
            raise InputFileNotFound(file_path) from None

        try:
            # One business action = one transaction, and this method is the
            # top of the action, so it owns it. begin() commits when the
            # block ends and rolls back if anything inside raises, so a
            # single duplicate rejects the whole batch.
            with self._engine.begin() as conn:
                rows_inserted = self.ingest_rows(conn, parsed.rows, source)
        except DuplicateInstrument:
            # By now the rollback has already happened.
            log.error("Ingest rolled back, nothing inserted")
            raise

        result = IngestResult(
            lines_read=parsed.lines_read,
            rows_inserted=rows_inserted,
            lines_failed=parsed.lines_failed,
        )
        log.info("Ingest finished: %s", result.model_dump())
        return result

    def ingest_rows(self, conn: Connection, rows: list[dict], source: str) -> int:
        """Insert rows inside the caller's transaction; never commits.

        Raises DuplicateInstrument if any row clashes with a stored one. The
        caller's transaction is still usable afterwards.
        """
        try:
            # A savepoint, so a failure undoes only this insert. Without it
            # Postgres marks the whole transaction as aborted, and a caller
            # that catches the error could not run another statement.
            with conn.begin_nested():
                return repository.insert_instruments(conn, rows, source)
        except IntegrityError as exc:
            # Only duplicates become a domain error. Any other constraint
            # failure is a bug, and should surface as one (500).
            if getattr(exc.orig, "sqlstate", None) != UNIQUE_VIOLATION:
                raise
            # Only the savepoint is rolled back; the caller decides the rest.
            # The raw Postgres text (constraint name, SQL DETAIL) goes to the
            # log only: the error's message is what clients see.
            log.error("Duplicate instrument, savepoint rolled back: %s", exc.orig)
            raise DuplicateInstrument(
                f"Instrument already exists for this source: source={source}"
            ) from exc

    def get_instrument(self, source: str, isin: str) -> StoredInstrument:
        """Raises InstrumentNotFound if there is no row for (source, isin)."""
        # connect(), not begin(): a single read has nothing to commit. The
        # connection still runs in a transaction, rolled back on close.
        with self._engine.connect() as conn:
            return self.get_instrument_in(conn, source, isin)

    def get_instrument_in(
        self, conn: Connection, source: str, isin: str
    ) -> StoredInstrument:
        """get_instrument on the caller's connection, so it also sees rows
        that transaction has written but not yet committed."""
        row = repository.get_instrument(conn, source, isin)
        if row is None:
            raise InstrumentNotFound(source, isin)
        return StoredInstrument(**row)
