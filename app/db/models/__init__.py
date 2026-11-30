"""Every table in the app, one module per domain.

Importing this package imports every model module, so all tables are on
Base.metadata. It is the one import Alembic (alembic/env.py) and the ER
diagram (scripts/gen_erd.py) need. When you add a module here, import it
below; tests/unit/test_db_models.py fails until you do.
"""

from app.db.models.instrument import IngestJob, InstrumentSource

__all__ = ["IngestJob", "InstrumentSource"]
