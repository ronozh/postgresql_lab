"""The committed ER diagram must match the models.

Cross-cutting (covers every feature's models), so it lives in tests/unit/,
not in a feature folder.
"""

import pytest
from sqlalchemy import BigInteger, Column, ForeignKey, MetaData, Numeric, Table, Text

from scripts.gen_erd import ERD_JS_PATH, ERD_PATH, load_metadata, render_erd, render_erd_js

pytestmark = pytest.mark.unit


REGENERATE = (
    "is out of date with the models. Regenerate it with `make docs` "
    "(or `.venv/bin/python -m scripts.gen_erd`) and commit the result."
)


def test_committed_erd_matches_models():
    expected = render_erd(load_metadata())
    committed = ERD_PATH.read_text() if ERD_PATH.exists() else ""

    assert committed == expected, f"docs/erd.mmd {REGENERATE}"


def test_committed_erd_js_matches_models():
    # The copy the HTML docs load (docs/assets/erd.js) must match too.
    expected = render_erd_js(render_erd(load_metadata()))
    committed = ERD_JS_PATH.read_text() if ERD_JS_PATH.exists() else ""

    assert committed == expected, f"docs/assets/erd.js {REGENERATE}"


def test_foreign_keys_and_type_names_render():
    # The app has no foreign keys yet, so the test above never exercises this
    # path. A two-table schema in memory does.
    md = MetaData(naming_convention={"fk": "fk_%(table_name)s_%(column_0_name)s"})
    Table("parent", md, Column("id", BigInteger, primary_key=True))
    Table(
        "child",
        md,
        Column("id", BigInteger, primary_key=True),
        Column("parent_id", BigInteger, ForeignKey("parent.id"), nullable=False),
        Column("note", Text),
        Column("amount", Numeric(10, 4)),
    )

    erd = render_erd(md)

    assert '        bigint parent_id FK "not null"' in erd
    assert '        text note "null"' in erd
    # Mermaid types must be one word: no spaces inside the type.
    assert '        numeric(10,4) amount "null"' in erd
    assert '    parent ||--o{ child : "fk_child_parent_id"' in erd
