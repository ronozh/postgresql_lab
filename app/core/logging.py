"""Logging setup. Called once, from main.py.

(This module is app.core.logging; the `import logging` below is still the
standard library, because Python 3 imports are absolute.)
"""

import logging
import sys

from app.core.config import get_settings
from app.core.request_id import install_log_record_factory


def setup_logging() -> None:
    settings = get_settings()
    # Every record gets request_id (see app/core/request_id.py), so the
    # format below can use it; "-" when no request is being served.
    install_log_record_factory()

    # Configure once, at the root logger. Every module only calls
    # logging.getLogger(__name__) and inherits this format and level.
    logging.basicConfig(
        level=settings.log_level.upper(),
        # %(name)s is the logger name, i.e. the module path
        # ("app.instrument.service", "sqlalchemy.engine.Engine").
        format="%(asctime)s %(levelname)-7s [%(request_id)s] %(name)s: %(message)s",
        # stdout, so `docker compose logs api` shows it.
        stream=sys.stdout,
        # force=True replaces any handler someone installed before us.
        force=True,
    )

    # SQL echo: instead of create_engine(echo=True), which attaches its own
    # handler and duplicates lines, raise SQLAlchemy's logger to INFO so its
    # SQL goes through the handler and format above.
    if settings.sql_echo:
        logging.getLogger("sqlalchemy.engine").setLevel(logging.INFO)
