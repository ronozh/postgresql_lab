"""Object keys read from an S3 bucket: MinIO in Docker Compose, AWS S3 later.

Plain boto3, not the MinIO SDK: moving to real S3 is then a configuration
change (no endpoint URL), not a code change.
"""

from collections.abc import Iterator
from contextlib import contextmanager

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

# Error codes S3 (and MinIO) use for "no such object": NoSuchKey from
# GetObject, a bare 404 from HeadObject, which has no body to name it.
_MISSING = {"NoSuchKey", "404", "NotFound"}


def make_s3_client(endpoint_url: str | None, **kwargs):
    """A boto3 S3 client. A client (unlike a boto3 resource) is thread-safe,
    so one per process can serve every worker thread.

    Path-style addressing (http://host/bucket/key) because MinIO doesn't
    serve bucket names as subdomains (http://bucket.host/key) by default.
    Credentials and region come from the standard AWS_* environment
    variables unless passed in kwargs (tests do).
    """
    return boto3.client(
        "s3",
        endpoint_url=endpoint_url,
        config=Config(s3={"addressing_style": "path"}),
        **kwargs,
    )


class S3FileSource:
    def __init__(self, client, bucket: str):
        self._client = client
        self._bucket = bucket

    def exists(self, key: str) -> bool:
        try:
            self._client.head_object(Bucket=self._bucket, Key=key)
        except ClientError as exc:
            if exc.response["Error"]["Code"] in _MISSING:
                return False
            raise
        return True

    @contextmanager
    def open_lines(self, key: str) -> Iterator[Iterator[str]]:
        try:
            response = self._client.get_object(Bucket=self._bucket, Key=key)
        except ClientError as exc:
            if exc.response["Error"]["Code"] in _MISSING:
                raise FileNotFoundError(key) from None
            raise
        body = response["Body"]
        try:
            # Streamed in chunks and split into lines: the object is never
            # read into memory whole. iter_lines yields bytes per line.
            yield (line.decode("utf-8") for line in body.iter_lines())
        finally:
            body.close()
