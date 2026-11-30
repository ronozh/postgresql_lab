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
import time
from uuid import UUID

from sqlalchemy import Connection, Engine
from sqlalchemy.exc import IntegrityError

from app.core.errors import DomainError
from app.instrument import repository
from app.instrument.errors import (
    DuplicateInFile,
    DuplicateInstrument,
    IngestJobNotFound,
    InputObjectNotFound,
    InstrumentNotFound,
)
from app.instrument.reader import ReadResult, find_duplicate_isins, read_jsonl
from app.instrument.schemas import (
    IngestAccepted,
    IngestResult,
    StoredIngestJob,
    StoredInstrument,
)
from app.storage.base import FileSource

log = logging.getLogger(__name__)

# Postgres SQLSTATE for unique_violation. We match on the code rather than
# the message text, which can change between versions and locales.
UNIQUE_VIOLATION = "23505"


class InstrumentService:
    # The engine and the file source are passed in, not imported: the app
    # passes the real ones, tests pass a throwaway database and a folder or a
    # MinIO bucket. Only the outer methods use them; the inner ones work on
    # the caller's connection.
    def __init__(self, engine: Engine, files: FileSource, delay_per_row: float = 0.0):
        self._engine = engine
        self._files = files
        # Simulated slowness for the demo (a setting); 0 in tests.
        self._delay_per_row = delay_per_row

    def ingest_file(self, object_key: str, source: str) -> IngestResult:
        log.info("Ingest started: key=%s source=%s", object_key, source)

        # Read and parse before opening the transaction, so a slow file
        # doesn't hold a pooled connection and an open transaction.
        try:
            parsed = self._read(object_key)
        except FileNotFoundError:
            log.error("Object not found: %s", object_key)
            raise InputObjectNotFound(object_key) from None
        self._reject_duplicates_in_file(parsed)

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
        if not rows:
            return 0
        try:
            # A savepoint, so a failure undoes only this insert. Without it
            # Postgres marks the whole transaction as aborted, and a caller
            # that catches the error could not run another statement.
            with conn.begin_nested():
                # Policy: the whole file or nothing. Name the clashes (first
                # five, in file order) so the vendor knows what to fix.
                file_isins = [row["isin"] for row in rows]
                stored = set(repository.existing_isins(conn, source, file_isins))
                if stored:
                    clashes = [isin for isin in file_isins if isin in stored]
                    log.warning(
                        "Instruments already stored, nothing inserted: source=%s count=%d",
                        source, len(clashes),
                    )
                    raise DuplicateInstrument(source, clashes)
                return repository.insert_instruments(conn, rows, source)
        except IntegrityError as exc:
            # Only duplicates become a domain error. Any other constraint
            # failure is a bug, and should surface as one (500).
            if getattr(exc.orig, "sqlstate", None) != UNIQUE_VIOLATION:
                raise
            # Another job inserted the same ISINs between our check and our
            # insert: the unique constraint is the final guard. Only the
            # savepoint is rolled back; the caller decides the rest. The raw
            # Postgres text goes to the log only.
            log.error("Duplicate instrument, savepoint rolled back: %s", exc.orig)
            raise DuplicateInstrument(source) from exc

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

    def create_job(self, object_key: str, source: str) -> IngestAccepted:
        """Record a queued ingest job. Raises InputObjectNotFound, creating nothing."""
        # Checked up front so a typo gets a 422 now, not a failed job later.
        if not self._files.exists(object_key):
            log.error("Object not found: %s", object_key)
            raise InputObjectNotFound(object_key)
        with self._engine.begin() as conn:
            job_id = repository.insert_job(conn, object_key, source)
        log.info("Ingest job queued: job_id=%s key=%s source=%s", job_id, object_key, source)
        return IngestAccepted(job_id=job_id, status="queued")

    def get_job(self, job_id: UUID) -> StoredIngestJob:
        """Raises IngestJobNotFound if there is no such job."""
        with self._engine.connect() as conn:
            row = repository.get_job(conn, job_id)
        if row is None:
            raise IngestJobNotFound(job_id)
        return StoredIngestJob(**row)

    def run_ingest_job(self, job_id: UUID) -> None:
        """Do the work of a queued job, recording status and progress.

        Takes only the id and reads the rest from the row, so a queue consumer
        could call it unchanged. Never raises: every outcome ends up in the
        job row, because nobody is waiting on this call to hear about it.
        """
        try:
            job = self.get_job(job_id)
        except IngestJobNotFound:
            log.error("Ingest job not found: job_id=%s", job_id)
            return
        try:
            # Slow work (reading, the per-row processing) runs outside any
            # transaction; each status change is its own short transaction,
            # committed at once so other connections can see it.
            parsed = self._read(job.object_key)
            self._reject_duplicates_in_file(parsed)
            self._update(job_id, status="running", rows_total=len(parsed.rows))
            log.info("Ingest job running: job_id=%s rows=%d", job_id, len(parsed.rows))
            for done in range(1, len(parsed.rows) + 1):
                time.sleep(self._delay_per_row)
                self._update(job_id, rows_processed=done)

            # The data and the final status in ONE transaction: the rows
            # exist if and only if the job says succeeded.
            with self._engine.begin() as conn:
                self.ingest_rows(conn, parsed.rows, job.source)
                repository.update_job(conn, job_id, status="succeeded")
            log.info("Ingest job succeeded: job_id=%s", job_id)
        except FileNotFoundError:
            # The object was there at create_job, and has gone since.
            self._fail(job_id, str(InputObjectNotFound(job.object_key)))
        except DomainError as exc:
            # Expected outcomes (a duplicate): the data transaction has rolled
            # back; record why, in words a client may see.
            self._fail(job_id, str(exc))
        except Exception:
            # A bug: keep the traceback in the log, and still never leave the
            # job "running".
            log.exception("Ingest job crashed: job_id=%s", job_id)
            self._fail(job_id, "Unexpected error; see the server log")

    def _read(self, object_key: str) -> ReadResult:
        """Stream and parse one object. Raises FileNotFoundError if missing.

        Called before any transaction opens: reading may be slow (a large
        object, a network store), and must not hold a database connection.
        """
        with self._files.open_lines(object_key) as lines:
            return read_jsonl(lines)

    @staticmethod
    def _reject_duplicates_in_file(parsed: ReadResult) -> None:
        """Policy: a repeated ISIN inside one file rejects the whole file.

        Checked in Python, before any database work: the reader knows the
        line numbers, so the message can point at the lines to fix.
        """
        clashes = find_duplicate_isins(parsed)
        if clashes:
            raise DuplicateInFile(clashes)

    def _update(self, job_id: UUID, **values) -> None:
        with self._engine.begin() as conn:
            repository.update_job(conn, job_id, **values)

    def _fail(self, job_id: UUID, error: str) -> None:
        # A separate transaction from the failed work, so it can commit.
        log.warning("Ingest job failed: job_id=%s error=%s", job_id, error)
        try:
            self._update(job_id, status="failed", error=error)
        except Exception:
            log.exception("Could not mark ingest job failed: job_id=%s", job_id)
