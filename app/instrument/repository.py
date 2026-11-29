"""SQL only. Each function takes a Connection that is already inside a
transaction, runs statements, and never commits: the caller (the service)
decides when a unit of work ends.

This is the only file to change when comparing insert strategies later
(plain bulk insert vs ON CONFLICT vs COPY).
"""

from sqlalchemy import Connection, RowMapping, insert, select

from app.instrument.models import InstrumentSource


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
