"""Add device status history, supply links, and installations.

Revision ID: 20261215_1000
Revises: 20261214_1400
Create Date: 2026-12-15 10:00:00
"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "20261215_1000"
down_revision: Union[str, None] = "20261214_1400"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("devices") as batch_op:
        batch_op.add_column(
            sa.Column("supply_item_id", sa.Integer(), nullable=True)
        )
        batch_op.create_foreign_key(
            "fk_devices_supply_item_id_supply_items",
            "supply_items",
            ["supply_item_id"],
            ["id"],
            ondelete="RESTRICT",
        )
    op.create_index("ix_devices_supply_item_id", "devices", ["supply_item_id"])
    op.add_column(
        "stock_issues",
        sa.Column("previous_status", sa.String(length=16), nullable=True),
    )
    op.create_table(
        "device_status_history",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "device_id",
            sa.Integer(),
            sa.ForeignKey("devices.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("previous_status", sa.String(length=16), nullable=True),
        sa.Column("new_status", sa.String(length=16), nullable=False),
        sa.Column(
            "changed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("reason", sa.String(length=200), nullable=True),
    )
    op.create_index(
        "ix_device_status_history_device_id",
        "device_status_history",
        ["device_id"],
    )
    op.create_table(
        "installations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "device_id",
            sa.Integer(),
            sa.ForeignKey("devices.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("customer_name", sa.String(length=200), nullable=False),
        sa.Column("address", sa.String(length=500), nullable=True),
        sa.Column("installed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("installed_by", sa.String(length=200), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_installations_device_id", "installations", ["device_id"])

    op.execute(
        sa.text(
            "INSERT INTO device_status_history "
            "(device_id, previous_status, new_status, changed_at, reason) "
            "SELECT id, NULL, status, created_at, 'Initial status' FROM devices"
        )
    )
    op.execute(
        sa.text(
            "UPDATE stock_issues SET previous_status = "
            "(SELECT status FROM devices WHERE devices.id = stock_issues.device_id) "
            "WHERE returned_at IS NULL AND device_id IS NOT NULL"
        )
    )
    op.execute(
        sa.text(
            "INSERT INTO device_status_history "
            "(device_id, previous_status, new_status, changed_at, reason) "
            "SELECT devices.id, stock_issues.previous_status, 'issued', "
            "stock_issues.issued_at, 'Migrated active issue' "
            "FROM devices JOIN stock_issues ON stock_issues.device_id = devices.id "
            "WHERE stock_issues.returned_at IS NULL"
        )
    )
    op.execute(
        sa.text(
            "UPDATE devices SET status = 'issued' WHERE id IN "
            "(SELECT device_id FROM stock_issues "
            "WHERE returned_at IS NULL AND device_id IS NOT NULL)"
        )
    )


def downgrade() -> None:
    op.drop_index("ix_installations_device_id", table_name="installations")
    op.drop_table("installations")
    op.drop_index(
        "ix_device_status_history_device_id", table_name="device_status_history"
    )
    op.drop_table("device_status_history")
    op.drop_column("stock_issues", "previous_status")
    op.drop_index("ix_devices_supply_item_id", table_name="devices")
    with op.batch_alter_table("devices") as batch_op:
        batch_op.drop_constraint(
            "fk_devices_supply_item_id_supply_items", type_="foreignkey"
        )
        batch_op.drop_column("supply_item_id")
