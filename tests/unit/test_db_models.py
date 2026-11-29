"""Every table lives in app/db/models/, and that package imports all of it.

Alembic (alembic/env.py) and the ER diagram (scripts/gen_erd.py) see the
schema by importing the single package app.db.models. A model module that
__init__.py forgets to import is invisible to them, and autogenerate would
then draft a DROP TABLE for it. These tests catch that.

Cross-cutting (covers every domain), so it lives in tests/unit/, not in a
feature folder.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Runs in a fresh interpreter: in this test process other tests may already
# have imported a model module directly, which would hide a missing import
# in app/db/models/__init__.py.
INSPECT = r"""
import json, pkgutil, sys

import app.db.models as models
from app.db.base import Base

on_disk = sorted(m.name for m in pkgutil.iter_modules(models.__path__))
imported = sorted(
    name.rsplit(".", 1)[1] for name in sys.modules if name.startswith("app.db.models.")
)
tables_via_package = sorted(Base.metadata.tables)

import app.main  # every feature: routers, services, repositories

tables_in_app = sorted(Base.metadata.tables)
mapped_elsewhere = sorted(
    f"{m.class_.__module__}.{m.class_.__name__}"
    for m in Base.registry.mappers
    if not m.class_.__module__.startswith("app.db.models.")
)
print(json.dumps({
    "on_disk": on_disk,
    "imported": imported,
    "tables_via_package": tables_via_package,
    "tables_in_app": tables_in_app,
    "mapped_elsewhere": mapped_elsewhere,
}))
"""


@pytest.fixture(scope="module")
def db_models():
    proc = subprocess.run(
        [sys.executable, "-c", INSPECT],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, f"importing app.db.models failed:\n{proc.stderr}"
    return json.loads(proc.stdout)


def test_models_package_imports_every_model_module(db_models):
    missing = sorted(set(db_models["on_disk"]) - set(db_models["imported"]))

    assert db_models["on_disk"], "app/db/models/ has no model modules"
    assert not missing, (
        f"app/db/models/__init__.py does not import {missing}. "
        "Add the import, or Alembic and the ER diagram won't see those tables."
    )


def test_every_table_is_defined_in_app_db_models(db_models):
    # Importing the whole app adds no tables beyond what the package defines...
    assert db_models["tables_in_app"] == db_models["tables_via_package"], (
        "Some tables are only defined when the app is imported, outside "
        "app/db/models/. Move them into app/db/models/<domain>.py."
    )
    # ...and no model class lives anywhere else.
    assert db_models["mapped_elsewhere"] == [], (
        f"Model classes outside app/db/models/: {db_models['mapped_elsewhere']}"
    )
