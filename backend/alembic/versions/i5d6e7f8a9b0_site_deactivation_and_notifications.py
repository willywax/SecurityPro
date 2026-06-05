"""Add site deactivation workflow and notifications table.

Revision ID: i5d6e7f8a9b0
Revises: h4c5d6e7f8a9
Create Date: 2026-06-04
"""
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from alembic import op

revision = "i5d6e7f8a9b0"
down_revision = "h4c5d6e7f8a9"
branch_labels = None
depends_on = None


def upgrade():
    # ── sites: deactivation workflow columns ─────────────────────────────────
    op.add_column("sites", sa.Column("deactivation_status", sa.String(), nullable=True))
    op.add_column("sites", sa.Column("deactivation_requested_by", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("sites", sa.Column("deactivation_requested_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("sites", sa.Column("deactivation_reason", sa.Text(), nullable=True))
    op.add_column("sites", sa.Column("deactivation_approved_by", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("sites", sa.Column("deactivation_approved_at", sa.DateTime(timezone=True), nullable=True))

    op.create_foreign_key("fk_sites_deactivation_requested_by", "sites", "users", ["deactivation_requested_by"], ["id"], ondelete="SET NULL")
    op.create_foreign_key("fk_sites_deactivation_approved_by", "sites", "users", ["deactivation_approved_by"], ["id"], ondelete="SET NULL")

    # ── notifications table ──────────────────────────────────────────────────
    op.create_table(
        "notifications",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False, server_default=sa.text("gen_random_uuid()")),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("type", sa.String(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("reference_type", sa.String(), nullable=True),
        sa.Column("reference_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("action_url", sa.String(), nullable=True),
        sa.Column("is_read", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("requires_action", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True, server_default=sa.text("now()")),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_notifications_user_id", "notifications", ["user_id"])
    op.create_index("ix_notifications_org_id", "notifications", ["org_id"])


def downgrade():
    op.drop_index("ix_notifications_org_id", table_name="notifications")
    op.drop_index("ix_notifications_user_id", table_name="notifications")
    op.drop_table("notifications")

    op.drop_constraint("fk_sites_deactivation_approved_by", "sites", type_="foreignkey")
    op.drop_constraint("fk_sites_deactivation_requested_by", "sites", type_="foreignkey")
    op.drop_column("sites", "deactivation_approved_at")
    op.drop_column("sites", "deactivation_approved_by")
    op.drop_column("sites", "deactivation_reason")
    op.drop_column("sites", "deactivation_requested_at")
    op.drop_column("sites", "deactivation_requested_by")
    op.drop_column("sites", "deactivation_status")
