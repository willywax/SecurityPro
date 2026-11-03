"""add employee_status_history (audit log of employment status changes) + backfill.

Revision ID: a7c1e9d3b5f2
Revises: 289a5091ff2e

Additive only: new table, no changes to existing columns. Backfill inserts one
"Initial record (backfill)" row per employee that has no history yet (idempotent).
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "a7c1e9d3b5f2"
down_revision = "289a5091ff2e"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "employee_status_history",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("employee_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("previous_status", sa.String(), nullable=True),
        sa.Column("new_status", sa.String(), nullable=False),
        sa.Column("changed_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("changed_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("employment_period_number", sa.Integer(), nullable=True),
    )
    op.create_index("ix_employee_status_history_org_id", "employee_status_history", ["org_id"])
    op.create_index("ix_employee_status_history_employee_id", "employee_status_history", ["employee_id"])
    op.create_index("ix_employee_status_history_changed_at", "employee_status_history", ["changed_at"])

    op.execute(
        """
        INSERT INTO employee_status_history
            (id, org_id, employee_id, previous_status, new_status, changed_at, reason, employment_period_number)
        SELECT gen_random_uuid(), e.org_id, e.id, NULL, lower(e.employment_status::text),
               e.created_at, 'Initial record (backfill)', e.total_employment_periods
        FROM employees e
        WHERE NOT EXISTS (SELECT 1 FROM employee_status_history h WHERE h.employee_id = e.id)
        """
    )


def downgrade():
    op.drop_index("ix_employee_status_history_changed_at", table_name="employee_status_history")
    op.drop_index("ix_employee_status_history_employee_id", table_name="employee_status_history")
    op.drop_index("ix_employee_status_history_org_id", table_name="employee_status_history")
    op.drop_table("employee_status_history")
