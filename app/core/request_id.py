"""A request id on every response and every log line written while serving it.

With two workers, background jobs and long event streams, log lines from
different requests interleave. One id per request, on each line and in the
X-Request-ID response header, lets you follow one ingest from its POST to
the end of its job in `docker compose logs api`.

Two pieces:
- RequestIdMiddleware, a pure ASGI middleware, picks the id and keeps it in
  a ContextVar for the duration of the request (background tasks included:
  they run inside the request).
- A log record factory copies the ContextVar onto every record.
"""

import logging
import re
import uuid
from contextvars import ContextVar

# "-" outside a request: start-up, the listener, anything not serving one.
request_id_var: ContextVar[str] = ContextVar("request_id", default="-")

# What we accept from a client or proxy. Anything else is replaced, because
# the id is written into log lines: a raw client string could forge lines
# (log injection) or flood them.
_VALID_ID = re.compile(r"[A-Za-z0-9._-]{1,64}")


def _choose_id(headers: list[tuple[bytes, bytes]]) -> str:
    incoming = dict(headers).get(b"x-request-id", b"").decode("latin-1")
    # fullmatch: a "$" anchor would still accept a trailing newline.
    return incoming if _VALID_ID.fullmatch(incoming) else uuid.uuid4().hex


class RequestIdMiddleware:
    """Pure ASGI, on purpose: @app.middleware("http") (BaseHTTPMiddleware)
    wraps the response in its own stream, which gets in the way of streaming
    responses such as the job event stream."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = _choose_id(scope["headers"])

        async def send_with_id(message):
            if message["type"] == "http.response.start":
                headers = [*message.get("headers", []), (b"x-request-id", request_id.encode())]
                message = {**message, "headers": headers}
            await send(message)

        token = request_id_var.set(request_id)
        try:
            await self.app(scope, receive, send_with_id)
        finally:
            request_id_var.reset(token)


def install_log_record_factory() -> None:
    """Give every LogRecord a request_id attribute. Safe to call twice.

    A record factory rather than a logging.Filter: a filter on a logger
    doesn't run for records propagated from child loggers, while the factory
    covers every record, from our code, libraries and pytest's caplog alike.
    """
    previous = logging.getLogRecordFactory()
    if getattr(previous, "adds_request_id", False):
        return

    def factory(*args, **kwargs):
        record = previous(*args, **kwargs)
        record.request_id = request_id_var.get()
        return record

    factory.adds_request_id = True
    logging.setLogRecordFactory(factory)
