"""Add employees.employee_type (guard | staff) and backfill from job_title.

Revision ID: 289a5091ff2e
Revises: b94c3a7e102d

Backfill: job titles containing guard/security/watchman become 'guard', everything
else (including NULL job titles) becomes 'staff'. Users can correct it via the edit form.
New rows default to 'guard'.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "289a5091ff2e"
down_revision = "b94c3a7e102d"
branch_labels = None
depends_on = None

employee_type_enum = postgresql.ENUM("guard", "staff", name="employee_type", create_type=False)


def upgrade():
    employee_type_enum.create(op.get_bind(), checkfirst=True)
    op.add_column(
        "employees",
        sa.Column("employee_type", employee_type_enum, nullable=False, server_default="guard"),
    )
    op.execute(
        """
        UPDATE employees
        SET employee_type = CASE
            WHEN job_title ILIKE ANY (ARRAY['%guard%', '%security%', '%watchman%']) THEN 'guard'::employee_type
            ELSE 'staff'::employee_type
        END
        """
    )
    op.create_index("ix_employees_employee_type", "employees", ["employee_type"])


def downgrade():
    op.drop_index("ix_employees_employee_type", table_name="employees")
    op.drop_column("employees", "employee_type")
    employee_type_enum.drop(op.get_bind(), checkfirst=True)
