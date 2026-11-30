"""Parse JSONL lines into rows. Pure Python: no DB, no HTTP, no files.

The lines come from a FileSource (app/storage/): an open local file or a
streamed S3 object. Taking lines instead of a path keeps parsing independent
of where the file lives, and makes it testable with a list of strings.
"""

import json
import logging
from collections.abc import Iterable
from dataclasses import dataclass, field

log = logging.getLogger(__name__)


@dataclass
class ReadResult:
    rows: list[dict] = field(default_factory=list)
    # The file's line number for each row, in step with rows, so errors can
    # point at the exact line to fix.
    row_lines: list[int] = field(default_factory=list)
    lines_read: int = 0
    # Line numbers, not just a count, so callers and tests can see exactly
    # which lines were skipped.
    failed_lines: list[int] = field(default_factory=list)

    @property
    def lines_failed(self) -> int:
        return len(self.failed_lines)


def read_jsonl(lines: Iterable[str]) -> ReadResult:
    """Parse lines, with or without their trailing newline."""
    result = ReadResult()

    # One line at a time, never the whole file: memory stays flat no matter
    # how large the vendor file gets.
    for line_no, line in enumerate(lines, start=1):
        # A trailing newline or blank line isn't data, so we don't count it.
        if not line.strip():
            continue
        result.lines_read += 1

        try:
            obj = json.loads(line)
        except json.JSONDecodeError as exc:
            # One bad line shouldn't sink the file. Log the line number
            # (not the content, which could be huge) and move on.
            result.failed_lines.append(line_no)
            log.warning("Line %d: invalid JSON (%s), skipped", line_no, exc)
            continue

        # Valid JSON is not enough: isin goes into a NOT NULL column, and
        # without this check one bad row would fail the whole transaction.
        if not isinstance(obj, dict) or not obj.get("isin"):
            result.failed_lines.append(line_no)
            log.warning("Line %d: not an object with an 'isin', skipped", line_no)
            continue

        result.rows.append(obj)
        result.row_lines.append(line_no)

    return result


def find_duplicate_isins(result: ReadResult) -> dict[str, list[int]]:
    """ISINs that appear on more than one line -> those line numbers.

    In file order (by first appearance). Empty when every ISIN is unique.
    """
    lines_by_isin: dict[str, list[int]] = {}
    for row, line_no in zip(result.rows, result.row_lines):
        lines_by_isin.setdefault(row["isin"], []).append(line_no)
    return {isin: lines for isin, lines in lines_by_isin.items() if len(lines) > 1}
