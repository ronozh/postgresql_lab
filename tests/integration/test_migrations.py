"""Migrations must be reversible: downgrade to nothing, then back to head."""

import pytest
from alembic import command
from sqlalchemy import inspect, text

pytestmark = pytest.mark.integration


def test_downgrade_base_then_upgrade_head(engine, alembic_config):
    command.downgrade(alembic_config, "base")
    # Every downgrade() ran: no feature tables left, and no recorded version.
    assert not inspect(engine).has_table("instrument_source")
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM alembic_version")).scalar_one() == 0

    command.upgrade(alembic_config, "head")
    # Back to the full schema. This leaves the database at head, as the
    # other integration tests expect.
    assert inspect(engine).has_table("instrument_source")
    uniques = inspect(engine).get_unique_constraints("instrument_source")
    assert [u["name"] for u in uniques] == ["uq_instrument_source_isin_source"]
