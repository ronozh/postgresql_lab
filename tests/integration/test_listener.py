"""app/db/listener.py against PostgreSQL: one LISTEN connection, fanned out
to in-process subscribers by payload."""

import asyncio

import pytest
from sqlalchemy import text

from app.db.listener import CLOSED, Listener

pytestmark = pytest.mark.integration


def notify(engine, payload):
    with engine.begin() as conn:
        conn.execute(text("SELECT pg_notify('test_channel', :p)"), {"p": payload})


def test_notification_reaches_only_subscribers_of_its_key(engine, postgres_url):
    async def scenario():
        listener = Listener(postgres_url, "test_channel")
        await listener.start()
        await listener.wait_listening()
        mine = listener.subscribe("job-1")
        other = listener.subscribe("job-2")

        await asyncio.to_thread(notify, engine, "job-1")

        assert await asyncio.wait_for(mine.get(), timeout=5) == "job-1"
        assert other.empty()
        await listener.stop()
        # Stopping ends every open subscription.
        assert await asyncio.wait_for(mine.get(), timeout=5) is CLOSED

    asyncio.run(scenario())
