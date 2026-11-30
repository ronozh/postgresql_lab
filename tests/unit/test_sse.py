"""Server-Sent Events wire format (app/core/sse.py)."""

import pytest

from app.core.sse import KEEPALIVE, format_event

pytestmark = pytest.mark.unit


def test_event_is_a_data_line_and_a_blank_line():
    assert format_event('{"status": "running"}') == 'data: {"status": "running"}\n\n'


def test_each_line_of_multiline_data_gets_its_own_prefix():
    # A bare newline inside data would end the field early.
    assert format_event("a\nb") == "data: a\ndata: b\n\n"


def test_keepalive_is_a_comment():
    # Lines starting with ":" are ignored by EventSource; they only keep
    # proxies and the browser from timing out an idle stream.
    assert KEEPALIVE == ": keepalive\n\n"
