"""Server-Sent Events wire format: just text, so no library is needed.

An event is one or more "data: ..." lines ended by a blank line. Lines that
start with ":" are comments: the browser ignores them, which makes them a
cheap keepalive.
"""

# Sent when nothing has happened for a while, so proxies and the browser
# don't close a quiet connection.
KEEPALIVE = ": keepalive\n\n"


def format_event(data: str) -> str:
    # Every line needs its own "data: " prefix: a bare newline would end the
    # field early. EventSource joins the lines back with "\n".
    return "".join(f"data: {line}\n" for line in data.split("\n")) + "\n"
