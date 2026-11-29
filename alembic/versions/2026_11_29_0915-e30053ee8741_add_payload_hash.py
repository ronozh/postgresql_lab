"""add payload_hash

Schema only: a nullable column, no code reads or writes it yet.
Drafted by `alembic revision --autogenerate`, reviewed by hand.

Revision ID: e30053ee8741
Revises: fe2e2408e1cd
Create Date: 2026-11-29 09:15:46.258200+00:00

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e30053ee8741"
# The previous step in the chain: the baseline migration.
down_revision: Union[str, Sequence[str], None] = "fe2e2408e1cd"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Nullable, so existing rows stay valid with NULL. In Postgres 11+ adding
    # a nullable column without a default is a metadata-only change: no table
    # rewrite, instant even on a large table.
    op.add_column("instrument_source", sa.Column("payload_hash", sa.Text(), nullable=True))


def downgrade() -> None:
    # Destroys any hashes stored by then. Acceptable: a hash is derived data
    # and can be recalculated from payload. A downgrade that dropped source
    # data would need a much harder look.
    op.drop_column("instrument_source", "payload_hash")
