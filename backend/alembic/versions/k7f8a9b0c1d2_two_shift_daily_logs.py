"""Convert daily logs to one two-shift log per site and day.

Revision ID: k7f8a9b0c1d2
Revises: j6e7f8a9b0c1
"""
from alembic import op
import sqlalchemy as sa

revision = "k7f8a9b0c1d2"
down_revision = "j6e7f8a9b0c1"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("daily_logs", sa.Column("morning_submitted", sa.Boolean(), nullable=False, server_default="false"))
    op.add_column("daily_logs", sa.Column("morning_submitted_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("daily_logs", sa.Column("evening_submitted", sa.Boolean(), nullable=False, server_default="false"))
    op.add_column("daily_logs", sa.Column("evening_submitted_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("daily_logs", sa.Column("log_status", sa.String(), nullable=False, server_default="incomplete"))
    op.execute("""
        UPDATE daily_logs SET
          morning_submitted = shift IN ('morning', 'full_day'),
          evening_submitted = shift IN ('afternoon', 'night', 'full_day'),
          morning_submitted_at = CASE WHEN shift IN ('morning', 'full_day') THEN submission_time END,
          evening_submitted_at = CASE WHEN shift IN ('afternoon', 'night', 'full_day') THEN submission_time END,
          log_status = CASE WHEN shift = 'full_day' THEN 'complete' WHEN shift = 'morning' THEN 'morning_only' ELSE 'evening_only' END
    """)
    # Preserve old attendance meaning while assigning legacy records to their old shift.
    op.add_column("daily_log_attendance", sa.Column("shift_assignment", sa.String(), nullable=False, server_default="both"))
    op.add_column("daily_log_attendance", sa.Column("morning_status", sa.String(), nullable=False, server_default="na"))
    op.add_column("daily_log_attendance", sa.Column("evening_status", sa.String(), nullable=False, server_default="na"))
    op.add_column("daily_log_attendance", sa.Column("morning_notes", sa.Text(), nullable=True))
    op.add_column("daily_log_attendance", sa.Column("evening_notes", sa.Text(), nullable=True))
    op.execute("""
        UPDATE daily_log_attendance a SET
          shift_assignment = CASE WHEN l.shift = 'morning' THEN 'morning' WHEN l.shift IN ('afternoon','night') THEN 'evening' ELSE 'both' END,
          morning_status = CASE WHEN l.shift IN ('morning','full_day') THEN a.status ELSE 'na' END,
          evening_status = CASE WHEN l.shift IN ('afternoon','night','full_day') THEN a.status ELSE 'na' END,
          morning_notes = CASE WHEN l.shift IN ('morning','full_day') THEN a.notes END,
          evening_notes = CASE WHEN l.shift IN ('afternoon','night','full_day') THEN a.notes END
        FROM daily_logs l WHERE l.id = a.log_id
    """)
    # Older data may contain one row per shift. Merge those rows into the oldest
    # log before enforcing the one-log-per-site/day invariant.
    op.execute("""
        UPDATE daily_logs canonical SET
          morning_submitted = EXISTS (SELECT 1 FROM daily_logs x WHERE x.org_id=canonical.org_id AND x.site_id=canonical.site_id AND x.log_date=canonical.log_date AND x.morning_submitted),
          evening_submitted = EXISTS (SELECT 1 FROM daily_logs x WHERE x.org_id=canonical.org_id AND x.site_id=canonical.site_id AND x.log_date=canonical.log_date AND x.evening_submitted),
          morning_submitted_at = (SELECT max(x.morning_submitted_at) FROM daily_logs x WHERE x.org_id=canonical.org_id AND x.site_id=canonical.site_id AND x.log_date=canonical.log_date),
          evening_submitted_at = (SELECT max(x.evening_submitted_at) FROM daily_logs x WHERE x.org_id=canonical.org_id AND x.site_id=canonical.site_id AND x.log_date=canonical.log_date),
          log_status = CASE
            WHEN EXISTS (SELECT 1 FROM daily_logs x WHERE x.org_id=canonical.org_id AND x.site_id=canonical.site_id AND x.log_date=canonical.log_date AND x.morning_submitted)
             AND EXISTS (SELECT 1 FROM daily_logs x WHERE x.org_id=canonical.org_id AND x.site_id=canonical.site_id AND x.log_date=canonical.log_date AND x.evening_submitted) THEN 'complete'
            WHEN EXISTS (SELECT 1 FROM daily_logs x WHERE x.org_id=canonical.org_id AND x.site_id=canonical.site_id AND x.log_date=canonical.log_date AND x.morning_submitted) THEN 'morning_only'
            ELSE 'evening_only' END
    """)
    op.execute("""
        UPDATE daily_log_attendance c SET
          shift_assignment = CASE WHEN c.shift_assignment <> d.shift_assignment THEN 'both' ELSE c.shift_assignment END,
          morning_status = CASE WHEN c.morning_status = 'na' THEN d.morning_status ELSE c.morning_status END,
          evening_status = CASE WHEN c.evening_status = 'na' THEN d.evening_status ELSE c.evening_status END,
          morning_notes = COALESCE(c.morning_notes, d.morning_notes),
          evening_notes = COALESCE(c.evening_notes, d.evening_notes)
        FROM daily_log_attendance d, daily_logs canonical, daily_logs duplicate
        WHERE c.log_id=canonical.id AND d.log_id=duplicate.id AND c.employee_id=d.employee_id
          AND canonical.org_id=duplicate.org_id AND canonical.site_id=duplicate.site_id
          AND canonical.log_date=duplicate.log_date AND canonical.id < duplicate.id
    """)
    op.execute("""
        DELETE FROM daily_log_attendance a
        USING daily_logs duplicate, daily_logs canonical
        WHERE a.log_id = duplicate.id
          AND duplicate.org_id = canonical.org_id AND duplicate.site_id = canonical.site_id
          AND duplicate.log_date = canonical.log_date AND canonical.id < duplicate.id
          AND EXISTS (SELECT 1 FROM daily_log_attendance c WHERE c.log_id = canonical.id AND c.employee_id = a.employee_id)
    """)
    op.execute("""
        UPDATE daily_log_attendance a SET log_id = canonical.id
        FROM daily_logs duplicate, daily_logs canonical
        WHERE a.log_id = duplicate.id
          AND duplicate.org_id = canonical.org_id AND duplicate.site_id = canonical.site_id
          AND duplicate.log_date = canonical.log_date AND canonical.id < duplicate.id
          AND canonical.id = (SELECT x.id FROM daily_logs x WHERE x.org_id=duplicate.org_id AND x.site_id=duplicate.site_id AND x.log_date=duplicate.log_date ORDER BY x.id LIMIT 1)
    """)
    op.execute("""
        UPDATE daily_log_incidents i SET log_id = canonical.id
        FROM daily_logs duplicate, daily_logs canonical
        WHERE i.log_id = duplicate.id
          AND duplicate.org_id = canonical.org_id AND duplicate.site_id = canonical.site_id
          AND duplicate.log_date = canonical.log_date AND canonical.id < duplicate.id
          AND canonical.id = (SELECT x.id FROM daily_logs x WHERE x.org_id=duplicate.org_id AND x.site_id=duplicate.site_id AND x.log_date=duplicate.log_date ORDER BY x.id LIMIT 1)
    """)
    op.execute("""
        DELETE FROM daily_logs duplicate USING daily_logs canonical
        WHERE duplicate.org_id=canonical.org_id AND duplicate.site_id=canonical.site_id
          AND duplicate.log_date=canonical.log_date AND duplicate.id > canonical.id
    """)
    op.drop_column("daily_log_attendance", "notes")
    op.drop_column("daily_log_attendance", "status")
    op.drop_column("daily_logs", "shift")
    op.create_unique_constraint("uq_daily_logs_org_site_date", "daily_logs", ["org_id", "site_id", "log_date"])
    op.create_unique_constraint("uq_daily_log_attendance_employee", "daily_log_attendance", ["log_id", "employee_id"])


def downgrade():
    op.drop_constraint("uq_daily_log_attendance_employee", "daily_log_attendance", type_="unique")
    op.drop_constraint("uq_daily_logs_org_site_date", "daily_logs", type_="unique")
    op.add_column("daily_logs", sa.Column("shift", sa.String(), nullable=False, server_default="full_day"))
    op.add_column("daily_log_attendance", sa.Column("status", sa.String(), nullable=False, server_default="present"))
    op.add_column("daily_log_attendance", sa.Column("notes", sa.Text(), nullable=True))
    op.execute("UPDATE daily_log_attendance SET status = CASE WHEN morning_status <> 'na' THEN morning_status ELSE evening_status END, notes = COALESCE(morning_notes, evening_notes)")
    for column in ("evening_notes", "morning_notes", "evening_status", "morning_status", "shift_assignment"):
        op.drop_column("daily_log_attendance", column)
    for column in ("log_status", "evening_submitted_at", "evening_submitted", "morning_submitted_at", "morning_submitted"):
        op.drop_column("daily_logs", column)
