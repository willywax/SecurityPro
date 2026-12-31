"""One active site allocation per employee (partial unique index).

Stops without changing anything if an employee already has more than one active row; a person must decide which
allocation is right. Revision ID: f3a6c8e1b5d9, revises e8b3d5f7a9c1, 2026-12-31.
"""
from alembic import op
import sqlalchemy as sa

revision = "f3a6c8e1b5d9"
down_revision = "e8b3d5f7a9c1"
branch_labels = None
depends_on = None

INDEX = "uq_esa_one_active_per_employee"
DUPLICATES = """
    SELECT a.org_id, e.employee_id AS code, count(*) AS active_rows,
           string_agg(a.id::text || ' (site ' || s.site_id || ', from ' || a.start_date || ')', ', ' ORDER BY a.start_date) AS rows
    FROM employee_site_allocations a
    JOIN employees e ON e.id = a.employee_id
    JOIN sites s ON s.id = a.site_id
    WHERE a.status = 'active'
    GROUP BY a.org_id, a.employee_id, e.employee_id
    HAVING count(*) > 1
    ORDER BY a.org_id, e.employee_id
"""


def upgrade():
    duplicates = op.get_bind().execute(sa.text(DUPLICATES)).all()
    if duplicates:
        lines = "\n".join(f"  org {d.org_id} employee {d.code}: {d.active_rows} active: {d.rows}" for d in duplicates)
        raise RuntimeError(
            f"{len(duplicates)} employee(s) have more than one active allocation; nothing was changed. "
            f"End the wrong allocations in the app, then run the migration again:\n{lines}")
    op.create_index(INDEX, "employee_site_allocations", ["employee_id"], unique=True,
                    postgresql_where=sa.text("status = 'active'"))


def downgrade():
    op.drop_index(INDEX, table_name="employee_site_allocations")
