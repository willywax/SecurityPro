"""Add contract extension fields to employee_contracts.

Revision ID: j6e7f8a9b0c1
Revises: i5d6e7f8a9b0
Create Date: 2026-06-06
"""
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from alembic import op

revision = "j6e7f8a9b0c1"
down_revision = "i5d6e7f8a9b0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "employee_contracts",
        sa.Column(
            "extended_from_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("employee_contracts.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "employee_contracts",
        sa.Column("is_extension", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index(
        "ix_employee_contracts_extended_from_id",
        "employee_contracts",
        ["extended_from_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_employee_contracts_extended_from_id", table_name="employee_contracts")
    op.drop_column("employee_contracts", "is_extension")
    op.drop_column("employee_contracts", "extended_from_id")
