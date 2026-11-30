"""X-Request-ID on every response (app/core/request_id.py), through the real
app. An unknown path is enough: Starlette's 404 still passes through the
middleware, and no service or database is involved."""

import re

import pytest
from fastapi.testclient import TestClient

from app.main import app

pytestmark = pytest.mark.api

GENERATED = re.compile(r"^[0-9a-f]{32}$")


@pytest.fixture
def client():
    return TestClient(app)


def test_every_response_gets_a_request_id(client):
    response = client.get("/no-such-route")

    assert GENERATED.match(response.headers["x-request-id"])


def test_each_request_gets_its_own_id(client):
    first = client.get("/no-such-route").headers["x-request-id"]
    second = client.get("/no-such-route").headers["x-request-id"]

    assert first != second


def test_a_valid_incoming_id_is_kept(client):
    # Lets a proxy (nginx) or a caller tie its own logs to ours.
    response = client.get("/no-such-route", headers={"X-Request-ID": "nginx-abc.123_x"})

    assert response.headers["x-request-id"] == "nginx-abc.123_x"


@pytest.mark.parametrize("bad", ["a b", "x" * 200, "<script>", "id;drop", ""])
def test_an_invalid_incoming_id_is_replaced(client, bad):
    # Never log an arbitrary client string: it could forge log lines.
    response = client.get("/no-such-route", headers={"X-Request-ID": bad})

    assert GENERATED.match(response.headers["x-request-id"])
