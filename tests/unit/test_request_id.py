"""The request id on log records (app/core/request_id.py)."""

import logging

import pytest

from app.core.request_id import install_log_record_factory, request_id_var

pytestmark = pytest.mark.unit


def make_record():
    # Exactly what Logger.makeRecord does: go through the installed factory.
    return logging.getLogRecordFactory()("t", logging.INFO, __file__, 1, "msg", None, None)


@pytest.fixture(autouse=True)
def factory():
    install_log_record_factory()


def test_record_outside_a_request_has_a_dash():
    assert make_record().request_id == "-"


def test_record_inside_a_request_carries_its_id():
    token = request_id_var.set("abc123")
    try:
        assert make_record().request_id == "abc123"
    finally:
        request_id_var.reset(token)


def test_installing_twice_doesnt_stack_factories():
    before = logging.getLogRecordFactory()
    install_log_record_factory()
    assert logging.getLogRecordFactory() is before
