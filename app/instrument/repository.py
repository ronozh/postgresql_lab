"""SQL only. Each function takes a Connection that is already inside a
transaction, runs statements, and never commits: the caller (the service)
decides when a unit of work ends.

This is the only file to change when comparing insert strategies later
(plain bulk insert vs ON CONFLICT vs COPY).
"""

from sqlalchemy import Connection, insert

from app.instrument.models import instrument_source


def insert_instruments(conn: Connection, rows: list[dict], source: str) -> int:
    """Bulk-insert rows for one source. Return the number of rows sent."""
    if not rows:
        return 0

    values = [{"isin": r["isin"], "source": source, "payload": r} for r in rows]

    # A list of dicts makes SQLAlchemy send one INSERT with many parameter
    # sets (executemany) rather than N separate round trips.
    conn.execute(insert(instrument_source), values)

    # All-or-nothing transaction: if the caller's commit succeeds, every row
    # is in. That is more reliable than the driver's executemany rowcount.
    return len(values)
