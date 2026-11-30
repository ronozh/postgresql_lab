"""One Postgres LISTEN connection per process, shared by every open stream.

Postgres NOTIFY reaches every connection that LISTENs on the channel, in any
process. That is what lets a job running in one uvicorn worker update a
browser whose stream is held by another worker. Each process opens a single
listening connection (not one per browser) and fans notifications out to
in-process subscribers: one asyncio.Queue per open stream, keyed by the
notification payload (for ingest jobs, the job id).

Generic: knows nothing about features. A notification only says "this key
changed"; subscribers re-read the database, which stays the only truth.
"""

import asyncio
import logging

import psycopg
from psycopg import sql
from sqlalchemy.engine import make_url

log = logging.getLogger(__name__)

# Put in every queue when the listener stops: the subscriber should end.
CLOSED = object()


class Listener:
    def __init__(self, database_url: str, channel: str):
        # psycopg wants a plain postgresql:// URL, not SQLAlchemy's
        # postgresql+psycopg:// form that the settings use.
        self._dsn = make_url(database_url).set(drivername="postgresql").render_as_string(
            hide_password=False
        )
        self._channel = channel
        self._subscribers: dict[str, set[asyncio.Queue]] = {}
        self._listening = asyncio.Event()
        self._task: asyncio.Task | None = None

    async def start(self) -> None:
        self._task = asyncio.create_task(self._run())

    async def wait_listening(self) -> None:
        """Wait until LISTEN is active (start() returns before it is)."""
        await self._listening.wait()

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        for queues in self._subscribers.values():
            for queue in queues:
                queue.put_nowait(CLOSED)

    def subscribe(self, key: str) -> asyncio.Queue:
        """A queue that gets an item each time `key` is notified."""
        queue: asyncio.Queue = asyncio.Queue()
        self._subscribers.setdefault(key, set()).add(queue)
        return queue

    def unsubscribe(self, key: str, queue: asyncio.Queue) -> None:
        queues = self._subscribers.get(key, set())
        queues.discard(queue)
        if not queues:
            self._subscribers.pop(key, None)

    async def _run(self) -> None:
        delay = 1.0
        while True:
            try:
                async with await psycopg.AsyncConnection.connect(
                    self._dsn, autocommit=True
                ) as conn:
                    await conn.execute(
                        sql.SQL("LISTEN {}").format(sql.Identifier(self._channel))
                    )
                    log.info("Listening for notifications on %s", self._channel)
                    delay = 1.0
                    self._listening.set()
                    # Notifications sent while we were disconnected are lost.
                    # Wake every subscriber once so each re-reads its state.
                    for key, queues in self._subscribers.items():
                        for queue in queues:
                            queue.put_nowait(key)
                    async for notify in conn.notifies():
                        for queue in self._subscribers.get(notify.payload, ()):
                            queue.put_nowait(notify.payload)
            except asyncio.CancelledError:
                raise
            except Exception:
                self._listening.clear()
                log.warning(
                    "Listener on %s lost its connection; retrying in %.0f s",
                    self._channel, delay, exc_info=True,
                )
                await asyncio.sleep(delay)
                delay = min(delay * 2, 30.0)
