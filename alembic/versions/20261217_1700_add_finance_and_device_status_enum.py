"""Add balance ledger and typed device statuses.

Revision ID: 20261217_1700
Revises: 20261217_1400
Create Date: 2026-12-17 17:00:00
"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "20261217_1700"
down_revision: Union[str, None] = "20261217_1400"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

device_status_values = (
    "active",
    "storage",
    "issued",
    "installed",
    "repair",
    "retired",
)


def upgrade() -> None:
    bind = op.get_bind()
    device_status_enum = postgresql.ENUM(
        *device_status_values,
        name="device_status_enum",
    )
    device_status_enum.create(bind, checkfirst=True)

    op.alter_column(
        "devices",
        "status",
        existing_type=sa.String(length=16),
        type_=device_status_enum,
        nullable=False,
        postgresql_using="status::text::device_status_enum",
    )
    op.alter_column(
        "device_status_history",
        "previous_status",
        existing_type=sa.String(length=16),
        type_=device_status_enum,
        nullable=True,
        postgresql_using="previous_status::text::device_status_enum",
    )
    op.alter_column(
        "device_status_history",
        "new_status",
        existing_type=sa.String(length=16),
        type_=device_status_enum,
        nullable=False,
        postgresql_using="new_status::text::device_status_enum",
    )
    op.alter_column(
        "stock_issues",
        "previous_status",
        existing_type=sa.String(length=16),
        type_=device_status_enum,
        nullable=True,
        postgresql_using="previous_status::text::device_status_enum",
    )

    op.add_column(
        "supplies",
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "account_balances",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.CheckConstraint(
            "amount >= 0",
            name="ck_account_balances_amount_nonnegative",
        ),
    )
    op.execute(
        sa.text("INSERT INTO account_balances (id, amount) VALUES (1, 0.00)")
    )
    op.create_table(
        "balance_transactions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("transaction_type", sa.String(length=32), nullable=False),
        sa.Column("supply_id", sa.Integer(), nullable=True),
        sa.Column("created_by", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "transaction_type IN ('deposit', 'supply_payment')",
            name="ck_balance_transactions_type",
        ),
        sa.CheckConstraint(
            "(transaction_type = 'deposit' AND amount > 0) OR "
            "(transaction_type = 'supply_payment' AND amount <= 0)",
            name="ck_balance_transactions_type_amount",
        ),
        sa.ForeignKeyConstraint(
            ["supply_id"],
            ["supplies.id"],
            name="fk_balance_transactions_supply_id_supplies",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name="fk_balance_transactions_created_by_users",
            ondelete="RESTRICT",
        ),
    )
    op.create_index(
        "ix_balance_transactions_supply_id",
        "balance_transactions",
        ["supply_id"],
    )
    op.create_index(
        "ix_balance_transactions_created_by",
        "balance_transactions",
        ["created_by"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_balance_transactions_created_by",
        table_name="balance_transactions",
    )
    op.drop_index(
        "ix_balance_transactions_supply_id",
        table_name="balance_transactions",
    )
    op.drop_table("balance_transactions")
    op.drop_table("account_balances")
    op.drop_column("supplies", "paid_at")

    device_status_enum = postgresql.ENUM(
        *device_status_values,
        name="device_status_enum",
    )
    op.alter_column(
        "stock_issues",
        "previous_status",
        existing_type=device_status_enum,
        type_=sa.String(length=16),
        nullable=True,
        postgresql_using="previous_status::text",
    )
    op.alter_column(
        "device_status_history",
        "new_status",
        existing_type=device_status_enum,
        type_=sa.String(length=16),
        nullable=False,
        postgresql_using="new_status::text",
    )
    op.alter_column(
        "device_status_history",
        "previous_status",
        existing_type=device_status_enum,
        type_=sa.String(length=16),
        nullable=True,
        postgresql_using="previous_status::text",
    )
    op.alter_column(
        "devices",
        "status",
        existing_type=device_status_enum,
        type_=sa.String(length=16),
        nullable=False,
        postgresql_using="status::text",
    )
    device_status_enum.drop(op.get_bind(), checkfirst=True)
