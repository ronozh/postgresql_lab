"""Domain exceptions for the instrument feature.

The service raises these instead of HTTPException, so it stays usable from a
CLI or batch job. Each subclasses a kind from app/core/errors.py; the handler
in app/main.py maps the kind to a status code. The message is what clients
see, so it never carries raw database text.
"""

from app.core.errors import Conflict, InvalidInput, NotFound

# Messages name at most this many clashes, so a bad file of 100,000 lines
# doesn't produce a 100,000-item message.
SHOWN = 5


def _first(items: list[str]) -> str:
    shown = ", ".join(items[:SHOWN])
    hidden = len(items) - SHOWN
    return f"{shown} and {hidden} more" if hidden > 0 else shown


def _lines(numbers: list[int]) -> str:
    head = ", ".join(str(n) for n in numbers[:-1])
    return f"lines {head} and {numbers[-1]}"


class InputObjectNotFound(InvalidInput):
    """The request names an object key that isn't stored.

    InvalidInput (422), not NotFound (404): the URL (/ingest) exists; it is
    the request body that refers to missing data.
    """

    def __init__(self, object_key: str):
        super().__init__(f"Object not found: {object_key}")
        self.object_key = object_key


class DuplicateInstrument(Conflict):
    """An (isin, source) pair in the batch is already stored; nothing was inserted.

    isins names the clashes when the service found them itself; without it
    (two jobs racing past that check, caught by the unique constraint) the
    message says only which source.
    """

    def __init__(self, source: str, isins: list[str] | None = None):
        message = f"Instrument already exists for this source: source={source}"
        if isins:
            message += f" isin={_first(isins)}"
        super().__init__(message)
        self.source = source
        self.isins = isins or []


class DuplicateInFile(InvalidInput):
    """The same ISIN appears on more than one line of one file.

    InvalidInput (422), not Conflict: the file itself is wrong, whatever is
    stored. clashes maps each repeated ISIN to its line numbers.
    """

    def __init__(self, clashes: dict[str, list[int]]):
        parts = [f"{isin} on {_lines(lines)}" for isin, lines in clashes.items()]
        shown = "; ".join(parts[:SHOWN])
        hidden = len(parts) - SHOWN
        message = f"Duplicate ISIN in file: {shown}"
        if hidden > 0:
            message += f"; and {hidden} more"
        super().__init__(message)
        self.clashes = clashes


class InstrumentNotFound(NotFound):
    def __init__(self, source: str, isin: str):
        super().__init__(f"Instrument not found: source={source} isin={isin}")
        self.source = source
        self.isin = isin


class IngestJobNotFound(NotFound):
    def __init__(self, job_id):
        super().__init__(f"Ingest job not found: job_id={job_id}")
        self.job_id = job_id
