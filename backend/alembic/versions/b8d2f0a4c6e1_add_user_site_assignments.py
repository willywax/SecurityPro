"""Add site manager assignments, role slug, and site events.

Revision ID: b8d2f0a4c6e1
Revises: a7c1e9d3b5f2
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "b8d2f0a4c6e1"
down_revision = "a7c1e9d3b5f2"
branch_labels = None
depends_on = None


def base_columns():
    return [
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.Column("created_by", postgresql.UUID(as_uuid=True)),
    ]


def upgrade():
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE user_role ADD VALUE IF NOT EXISTS 'SITE_MANAGER'")
    inspector = sa.inspect(op.get_bind())
    if "role_slug" not in {c["name"] for c in inspector.get_columns("roles")}:
        op.add_column("roles", sa.Column("role_slug", sa.String(), nullable=True))
        op.create_index("ix_roles_role_slug", "roles", ["role_slug"])
    if not inspector.has_table("user_site_assignments"):
        op.create_table("user_site_assignments", *base_columns(),
            sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("site_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("sites.id", ondelete="CASCADE"), nullable=False),
            sa.Column("assigned_date", sa.Date(), nullable=False),
            sa.Column("status", sa.String(), nullable=False, server_default="active"),
            sa.CheckConstraint("status IN ('active', 'inactive')", name="ck_user_site_assignment_status"),
        )
        for column in ("org_id", "user_id", "site_id"):
            op.create_index(f"ix_user_site_assignments_{column}", "user_site_assignments", [column])
        op.create_index("ix_user_site_assignments_scope", "user_site_assignments", ["org_id", "user_id", "status"])
    if not inspector.has_table("events"):
        op.create_table("events", *base_columns(),
            sa.Column("site_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("sites.id", ondelete="CASCADE"), nullable=False),
            sa.Column("title", sa.String(200), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("event_date", sa.Date(), nullable=False),
            sa.Column("status", sa.String(), nullable=False, server_default="open"),
        )
        op.create_index("ix_events_org_id", "events", ["org_id"])
        op.create_index("ix_events_site_id", "events", ["site_id"])


def downgrade():
    op.drop_table("events")
    op.drop_table("user_site_assignments")
    op.drop_index("ix_roles_role_slug", table_name="roles")
    op.drop_column("roles", "role_slug")
    # PostgreSQL enum values cannot be removed safely while users reference them.
