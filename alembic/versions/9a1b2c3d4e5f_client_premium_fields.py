"""Champs Premium des apps : concurrence, plafond quotidien, restrictions.

Revision ID: 9a1b2c3d4e5f
Revises: 78f61809d690
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "9a1b2c3d4e5f"
down_revision = "78f61809d690"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("clients") as batch:
        batch.add_column(sa.Column("concurrency", sa.Integer(), nullable=True))
        batch.add_column(
            sa.Column("daily_request_cap", sa.Integer(), nullable=False, server_default="0")
        )
        batch.add_column(
            sa.Column("allowed_models", sa.Text(), nullable=False, server_default="")
        )
        batch.add_column(
            sa.Column("allowed_sources", sa.Text(), nullable=False, server_default="")
        )


def downgrade() -> None:
    with op.batch_alter_table("clients") as batch:
        batch.drop_column("allowed_sources")
        batch.drop_column("allowed_models")
        batch.drop_column("daily_request_cap")
        batch.drop_column("concurrency")
