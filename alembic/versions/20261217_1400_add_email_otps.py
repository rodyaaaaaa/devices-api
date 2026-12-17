"""Add email OTP login.

Revision ID: 20261217_1400
Revises: 20261215_1230
Create Date: 2026-12-17 14:00:00
"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "20261217_1400"
down_revision: Union[str, None] = "20261215_1230"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_column("google_id")

    op.create_table(
        "email_otps",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_email_otps_email", "email_otps", ["email"])


def downgrade() -> None:
    op.drop_index("ix_email_otps_email", table_name="email_otps")
    op.drop_table("email_otps")
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(
            sa.Column("google_id", sa.String(length=255), nullable=False)
        )
        batch_op.create_unique_constraint("uq_users_google_id", ["google_id"])
