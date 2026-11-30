"""Object keys resolved under one local folder: for tests, and for running
without MinIO (FILE_SOURCE=local)."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


class LocalFileSource:
    def __init__(self, root: str | Path):
        self._root = Path(root).resolve()

    def _path(self, key: str) -> Path:
        # Second guard behind the request schema: a key may never reach a file
        # outside the root ("../secret", "/etc/passwd").
        path = (self._root / key).resolve()
        if not path.is_relative_to(self._root):
            raise ValueError(f"Object key points outside the file root: {key!r}")
        return path

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    @contextmanager
    def open_lines(self, key: str) -> Iterator[Iterator[str]]:
        # open() raises FileNotFoundError itself. Iterating the file object
        # reads one line at a time, so memory stays flat for any size.
        with open(self._path(key), encoding="utf-8") as f:
            yield f
