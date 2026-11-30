"""create ingest_job

One row per requested ingest: status and progress of the background job.
Drafted by `alembic revision --autogenerate`, reviewed by hand. The
operations are unchanged; only the layout and comments were tidied.

Revision ID: 132b9e367b48
Revises: e30053ee8741
Create Date: 2026-11-30 07:06:33.307957+00:00

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "132b9e367b48"
down_revision: Union[str, Sequence[str], None] = "e30053ee8741"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "ingest_job",
        # gen_random_uuid() is built into Postgres 13+; no extension needed.
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("file_path", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("rows_total", sa.Integer(), nullable=True),
        sa.Column("rows_processed", sa.Integer(), server_default="0", nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed')",
            name=op.f("ck_ingest_job_status"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ingest_job")),
    )


def downgrade() -> None:
    op.drop_table("ingest_job")
