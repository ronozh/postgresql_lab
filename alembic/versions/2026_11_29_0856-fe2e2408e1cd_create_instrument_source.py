"""create instrument_source

Baseline migration: the schema iteration 1 built with create_all.
Drafted by `alembic revision --autogenerate`, then reviewed by hand. The
operations are unchanged; only the layout and comments were tidied.

Revision ID: fe2e2408e1cd
Revises:
Create Date: 2026-11-29 08:56:49.937518+00:00

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "fe2e2408e1cd"
down_revision: Union[str, Sequence[str], None] = None  # None = first in the chain
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "instrument_source",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("isin", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        # op.f() marks a name as final: Alembic uses it as written instead of
        # running it through the naming convention a second time.
        sa.PrimaryKeyConstraint("id", name=op.f("pk_instrument_source")),
        sa.UniqueConstraint(
            "isin", "source", name=op.f("uq_instrument_source_isin_source")
        ),
    )


def downgrade() -> None:
    # Dropping the table also drops its constraints and identity sequence.
    op.drop_table("instrument_source")
