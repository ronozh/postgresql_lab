"""Domain exceptions for the instrument feature.

The service raises these instead of HTTPException, so it stays usable from a
CLI or batch job. Each subclasses a kind from app/core/errors.py; the handler
in app/main.py maps the kind to a status code. The message is what clients
see, so it never carries raw database text.
"""

from app.core.errors import Conflict, NotFound


class InputFileNotFound(NotFound):
    def __init__(self, file_path: str):
        super().__init__(f"File not found: {file_path}")
        self.file_path = file_path


class DuplicateInstrument(Conflict):
    """An (isin, source) pair in the batch already exists; nothing was inserted."""


class InstrumentNotFound(NotFound):
    def __init__(self, source: str, isin: str):
        super().__init__(f"Instrument not found: source={source} isin={isin}")
        self.source = source
        self.isin = isin


class IngestJobNotFound(NotFound):
    def __init__(self, job_id):
        super().__init__(f"Ingest job not found: job_id={job_id}")
        self.job_id = job_id
