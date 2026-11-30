"""The FileSource contract: what a service may ask of file storage."""

from contextlib import AbstractContextManager
from typing import Iterator, Protocol


class FileSource(Protocol):
    """Read vendor files by object key ("instruments/bonds.jsonl").

    Both methods raise FileNotFoundError for a missing object, whatever the
    backend, so the service handles "missing" one way. The same contract
    tests run against every implementation (tests/integration/storage/).
    """

    def exists(self, key: str) -> bool:
        """Whether an object is stored under this key."""
        ...

    def open_lines(self, key: str) -> AbstractContextManager[Iterator[str]]:
        """A context manager yielding the object's lines as str, streamed.

        Raises FileNotFoundError if there is no such object.
        """
        ...
