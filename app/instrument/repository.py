"""SQL only. Each function takes a Connection that is already inside a
transaction, runs statements, and never commits: the caller (the service)
decides when a unit of work ends.

This is the only file to change when comparing insert strategies later
(plain bulk insert vs ON CONFLICT vs COPY).
"""

from uuid import UUID

from sqlalchemy import (
    ARRAY,
    Connection,
    RowMapping,
    Text,
    any_,
    bindparam,
    func,
    insert,
    select,
    update,
)

from app.db.models import IngestJob, InstrumentSource

# The Postgres NOTIFY channel for ingest job changes. The payload is only the
# job id: listeners re-read the row, so the database stays the only truth.
INGEST_JOB_CHANNEL = "ingest_job"


def insert_instruments(conn: Connection, rows: list[dict], source: str) -> int:
    """Bulk-insert rows for one source. Return the number of rows sent."""
    if not rows:
        return 0

    values = [{"isin": r["isin"], "source": source, "payload": r} for r in rows]

    # A list of dicts makes SQLAlchemy send one INSERT with many parameter
    # sets (executemany) rather than N separate round trips.
    conn.execute(insert(InstrumentSource), values)

    # All-or-nothing transaction: if the caller's commit succeeds, every row
    # is in. That is more reliable than the driver's executemany rowcount.
    return len(values)


def existing_isins(conn: Connection, source: str, isins: list[str]) -> list[str]:
    """Which of these ISINs are already stored for this source."""
    # isin = ANY(:isins) sends the whole list as ONE array parameter. An
    # IN (...) clause would send one parameter per ISIN, and Postgres allows
    # at most 65,535 per statement: a large vendor file would break it.
    query = select(InstrumentSource.isin).where(
        InstrumentSource.source == source,
        InstrumentSource.isin == any_(bindparam("isins", isins, type_=ARRAY(Text))),
    )
    return list(conn.execute(query).scalars())


def get_instrument(conn: Connection, source: str, isin: str) -> RowMapping | None:
    """One stored row for (source, isin), or None if there is none."""
    query = select(
        InstrumentSource.isin,
        InstrumentSource.source,
        InstrumentSource.payload,
        InstrumentSource.received_at,
    ).where(InstrumentSource.source == source, InstrumentSource.isin == isin)
    # one_or_none(): the unique constraint on (isin, source) guarantees at
    # most one row, and this would raise rather than hide it if that broke.
    return conn.execute(query).mappings().one_or_none()


def insert_job(conn: Connection, object_key: str, source: str) -> UUID:
    """A new job in status queued. Return its id."""
    stmt = (
        insert(IngestJob)
        .values(object_key=object_key, source=source, status="queued")
        .returning(IngestJob.id)
    )
    return conn.execute(stmt).scalar_one()


def get_job(conn: Connection, job_id: UUID) -> RowMapping | None:
    """One job, or None. The id comes back as job_id, the name the API uses."""
    query = select(
        IngestJob.id.label("job_id"),
        IngestJob.source,
        IngestJob.object_key,
        IngestJob.status,
        IngestJob.rows_total,
        IngestJob.rows_processed,
        IngestJob.error,
        IngestJob.created_at,
    ).where(IngestJob.id == job_id)
    return conn.execute(query).mappings().one_or_none()


def update_job(conn: Connection, job_id: UUID, **values) -> None:
    """Change a job's columns and tell listeners, in the caller's transaction.

    pg_notify runs in the same transaction as the UPDATE. Postgres delivers
    a notification only when that transaction commits and drops it on
    rollback, so a listener is never told about a state that isn't stored.
    """
    conn.execute(update(IngestJob).where(IngestJob.id == job_id).values(**values))
    conn.execute(select(func.pg_notify(INGEST_JOB_CHANNEL, str(job_id))))
