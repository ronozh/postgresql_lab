"""Read a JSONL file and load it into instrument_source.

Two plain functions: read_jsonl() has no database code and insert_rows()
has no file code, so each can be tested or replaced on its own later.
"""

import json
import logging

from sqlalchemy import insert

from app.db import engine, instrument_source

log = logging.getLogger(__name__)


def read_jsonl(file_path: str) -> tuple[list[dict], int, int]:
    """Return (valid_rows, lines_read, lines_failed)."""
    rows: list[dict] = []
    lines_read = 0
    lines_failed = 0

    # Iterate the file object line by line instead of f.read(): memory stays
    # flat no matter how large the vendor file gets.
    with open(file_path, encoding="utf-8") as f:
        for line_no, line in enumerate(f, start=1):
            # A trailing newline or blank line isn't data, so we don't count it.
            if not line.strip():
                continue
            lines_read += 1

            try:
                obj = json.loads(line)
            except json.JSONDecodeError as exc:
                # One bad line shouldn't sink the file. Log the line number
                # (not the content, which could be huge) and move on.
                lines_failed += 1
                log.warning("Line %d: invalid JSON (%s), skipped", line_no, exc)
                continue

            # Valid JSON is not enough: isin goes into a NOT NULL column, and
            # without this check one bad row would fail the whole transaction.
            if not isinstance(obj, dict) or not obj.get("isin"):
                lines_failed += 1
                log.warning("Line %d: not an object with an 'isin', skipped", line_no)
                continue

            rows.append(obj)

    return rows, lines_read, lines_failed


def insert_rows(rows: list[dict], source: str) -> int:
    """Insert all rows in one transaction. Return the number inserted."""
    if not rows:
        return 0

    values = [{"isin": r["isin"], "source": source, "payload": r} for r in rows]

    # Passing a list of dicts to execute() makes SQLAlchemy send one INSERT
    # statement with many parameter sets (executemany), not N round trips of
    # separate statements.
    #
    # engine.begin() wraps it in a single transaction: all rows commit
    # together, or, if any row fails (e.g. a duplicate (isin, source)),
    # the exception escapes the block and *none* of them are kept.
    with engine.begin() as conn:
        conn.execute(insert(instrument_source), values)

    # Reaching this line means the commit succeeded, and in an all-or-nothing
    # transaction that means every row is in. That is more reliable than the
    # driver's rowcount for executemany.
    return len(values)
