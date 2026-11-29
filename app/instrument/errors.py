"""Domain exceptions for the instrument feature.

The service raises these instead of HTTPException, so it stays usable from a
CLI or batch job. The router alone decides which HTTP status each one means.
"""


class InputFileNotFound(Exception):
    def __init__(self, file_path: str):
        super().__init__(f"File not found: {file_path}")
        self.file_path = file_path


class DuplicateInstrument(Exception):
    """An (isin, source) pair in the batch already exists; nothing was inserted."""


class InstrumentNotFound(Exception):
    def __init__(self, source: str, isin: str):
        super().__init__(f"Instrument not found: source={source} isin={isin}")
        self.source = source
        self.isin = isin
