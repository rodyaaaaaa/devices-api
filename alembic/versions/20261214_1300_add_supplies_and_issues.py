"""Add supplies, stock issues, and device prices.

Revision ID: 20261214_1300
Revises: 20261214_1200
Create Date: 2026-12-14 13:00:00
"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "20261214_1300"
down_revision: Union[str, None] = "20261214_1200"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("devices") as batch_op:
        batch_op.add_column(sa.Column("price", sa.Numeric(12, 2), nullable=True))
        batch_op.add_column(sa.Column("issued_to", sa.String(length=200), nullable=True))
        batch_op.add_column(
            sa.Column("issued_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.create_check_constraint(
            "ck_devices_price_nonnegative",
            "price IS NULL OR price >= 0",
        )

    op.create_table(
        "supplies",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("supplier", sa.String(length=200), nullable=False),
        sa.Column("document_number", sa.String(length=100), nullable=True),
        sa.Column("supplied_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_table(
        "supply_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "supply_id",
            sa.Integer(),
            sa.ForeignKey("supplies.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("device_type", sa.String(length=16), nullable=False),
        sa.Column("manufacturer", sa.String(length=120), nullable=False),
        sa.Column("model", sa.String(length=120), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit_price", sa.Numeric(12, 2), nullable=False),
        sa.CheckConstraint("quantity > 0", name="ck_supply_items_quantity_positive"),
        sa.CheckConstraint("unit_price >= 0", name="ck_supply_items_price_nonnegative"),
    )
    op.create_index("ix_supply_items_supply_id", "supply_items", ["supply_id"])
    op.create_table(
        "stock_issues",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "supply_item_id",
            sa.Integer(),
            sa.ForeignKey("supply_items.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "device_id",
            sa.Integer(),
            sa.ForeignKey("devices.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("issued_to", sa.String(length=200), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("returned_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.CheckConstraint("quantity > 0", name="ck_stock_issues_quantity_positive"),
        sa.CheckConstraint(
            "(supply_item_id IS NOT NULL OR device_id IS NOT NULL) AND "
            "(device_id IS NULL OR quantity = 1)",
            name="ck_stock_issues_single_target",
        ),
    )
    op.create_index("ix_stock_issues_supply_item_id", "stock_issues", ["supply_item_id"])
    op.create_index("ix_stock_issues_device_id", "stock_issues", ["device_id"])


def downgrade() -> None:
    op.drop_index("ix_stock_issues_device_id", table_name="stock_issues")
    op.drop_index("ix_stock_issues_supply_item_id", table_name="stock_issues")
    op.drop_table("stock_issues")
    op.drop_index("ix_supply_items_supply_id", table_name="supply_items")
    op.drop_table("supply_items")
    op.drop_table("supplies")
    with op.batch_alter_table("devices") as batch_op:
        batch_op.drop_constraint("ck_devices_price_nonnegative", type_="check")
        batch_op.drop_column("issued_at")
        batch_op.drop_column("issued_to")
        batch_op.drop_column("price")
