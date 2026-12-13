"""Permissions de plug-ins par application.

Revision ID: b7c1d2e3f4a5
Revises: 9a1b2c3d4e5f
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "b7c1d2e3f4a5"
down_revision = "9a1b2c3d4e5f"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("clients") as batch:
        batch.add_column(
            sa.Column("allowed_plugins", sa.Text(), nullable=False, server_default="[]")
        )
        batch.add_column(
            sa.Column("allowed_tools", sa.Text(), nullable=False, server_default="[]")
        )


def downgrade() -> None:
    with op.batch_alter_table("clients") as batch:
        batch.drop_column("allowed_tools")
        batch.drop_column("allowed_plugins")
