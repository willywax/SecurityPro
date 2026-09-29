"""Add daily log list indexes.

Revision ID: a83b2f6d901c
Revises: fd2e9b24cce8

Existing indexes already cover daily_logs(submitted_by), attendance(log_id),
attendance(log_id, employee_id) (unique constraint), and incidents(log_id).
Retain those indexes rather than creating redundant copies.
"""
from alembic import op
import sqlalchemy as sa

revision = "a83b2f6d901c"
down_revision = "fd2e9b24cce8"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index("ix_daily_logs_org_log_date", "daily_logs", ["org_id", sa.text("log_date DESC")])
    op.create_index("ix_daily_logs_org_site_log_date", "daily_logs", ["org_id", "site_id", sa.text("log_date DESC")])
    op.create_index("ix_daily_logs_org_zone_log_date", "daily_logs", ["org_id", "zone_id", sa.text("log_date DESC")])
    op.create_index("ix_daily_logs_org_log_status", "daily_logs", ["org_id", "log_status"])


def downgrade():
    op.drop_index("ix_daily_logs_org_log_status", table_name="daily_logs")
    op.drop_index("ix_daily_logs_org_zone_log_date", table_name="daily_logs")
    op.drop_index("ix_daily_logs_org_site_log_date", table_name="daily_logs")
    op.drop_index("ix_daily_logs_org_log_date", table_name="daily_logs")
