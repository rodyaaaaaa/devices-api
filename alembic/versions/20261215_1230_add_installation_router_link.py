"""Add optional router association to installations.

Revision ID: 20261215_1230
Revises: 20261215_1000
Create Date: 2026-12-15 12:30:00
"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "20261215_1230"
down_revision: Union[str, None] = "20261215_1000"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("installations") as batch_op:
        batch_op.add_column(sa.Column("router_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_installations_router_id_devices",
            "devices",
            ["router_id"],
            ["id"],
            ondelete="RESTRICT",
        )
    op.create_index("ix_installations_router_id", "installations", ["router_id"])


def downgrade() -> None:
    op.drop_index("ix_installations_router_id", table_name="installations")
    with op.batch_alter_table("installations") as batch_op:
        batch_op.drop_constraint("fk_installations_router_id_devices", type_="foreignkey")
        batch_op.drop_column("router_id")
