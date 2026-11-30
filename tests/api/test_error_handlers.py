"""The one exception handler in app/main.py: domain error kind -> status code.

A throwaway app with test-only routes and the real handler, so these tests
don't add routes to the shared app. The instrument API tests prove the real
app's endpoints go through the same handler.
"""

import logging

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.errors import Conflict, DomainError, InvalidInput, NotFound
from app.main import app, domain_error_handler

pytestmark = pytest.mark.api

RAW_DB_TEXT = (
    'duplicate key value violates unique constraint "uq_instrument_source_isin_source"\n'
    "DETAIL:  Key (isin, source)=(AU0000ACGB01, VENDOR_A) already exists."
)


class ThingMissing(NotFound):
    """A feature-specific error: only its kind decides the status."""


ERRORS = {
    "not_found": lambda: NotFound("no such thing"),
    "conflict": lambda: Conflict("already there"),
    "invalid_input": lambda: InvalidInput("breaks a rule"),
    "feature_error": lambda: ThingMissing("no such thing"),
    "bare": lambda: DomainError("something is wrong"),
}


@pytest.fixture
def client():
    test_app = FastAPI()
    test_app.add_exception_handler(DomainError, domain_error_handler)

    @test_app.get("/raise/{name}")
    def raise_error(name: str):
        raise ERRORS[name]()

    @test_app.get("/crash")
    def crash():
        # A bug, not a domain error: it must not be mapped or echoed.
        raise RuntimeError(RAW_DB_TEXT)

    # Return the 500 response instead of re-raising, as a real server would.
    return TestClient(test_app, raise_server_exceptions=False)


def test_the_app_registers_the_handler():
    assert app.exception_handlers[DomainError] is domain_error_handler


@pytest.mark.parametrize(
    ("name", "status", "detail"),
    [
        ("not_found", 404, "no such thing"),
        ("conflict", 409, "already there"),
        ("invalid_input", 422, "breaks a rule"),
        ("feature_error", 404, "no such thing"),
        ("bare", 400, "something is wrong"),
    ],
)
def test_kind_decides_status_and_body_keeps_detail_shape(client, name, status, detail):
    response = client.get(f"/raise/{name}")

    assert response.status_code == status
    assert response.json() == {"detail": detail}


def test_domain_error_is_logged_as_warning(client, caplog):
    with caplog.at_level(logging.WARNING, logger="app.main"):
        client.get("/raise/conflict")

    [record] = [r for r in caplog.records if r.name == "app.main"]
    assert record.levelname == "WARNING"
    assert "409" in record.getMessage()
    assert "already there" in record.getMessage()


def test_unmapped_error_is_500_without_raw_text(client):
    response = client.get("/crash")

    assert response.status_code == 500
    assert "duplicate key" not in response.text
    assert "DETAIL" not in response.text
