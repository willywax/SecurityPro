"""bulk SMS: sms_campaigns and sms_messages

Expand-only: two new tables, nothing existing is touched, so the previous application image keeps
working on this schema.

Revision ID: e7a2c4f6b8d0
Revises: e6c9f2a4b8d1
Create Date: 2026-12-16 09:00:00.000000
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "e7a2c4f6b8d0"
down_revision = "e6c9f2a4b8d1"
branch_labels = None
depends_on = None


def _base_columns():
    return [
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
    ]


def upgrade() -> None:
    op.create_table(
        "sms_campaigns",
        *_base_columns(),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("status", sa.String(), nullable=False, server_default="queued"),
        sa.Column("recipient_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("segments", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("provider_invalid_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_by", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
    )
    op.create_index("ix_sms_campaigns_org_id", "sms_campaigns", ["org_id"])
    op.create_index("ix_sms_campaigns_org_created", "sms_campaigns", ["org_id", sa.text("created_at DESC")])

    op.create_table(
        "sms_messages",
        *_base_columns(),
        sa.Column("campaign_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("sms_campaigns.id", ondelete="CASCADE"), nullable=False),
        sa.Column("recipient_type", sa.String(), nullable=False),
        sa.Column("recipient_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("name", sa.String(), nullable=True),
        sa.Column("phone", sa.String(), nullable=False),
        sa.Column("rendered_text", sa.Text(), nullable=False),
        sa.Column("segments", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(), nullable=False, server_default="pending"),
        sa.Column("provider_message_id", sa.String(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("attempted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_sms_messages_org_id", "sms_messages", ["org_id"])
    op.create_index("ix_sms_messages_campaign_status", "sms_messages", ["campaign_id", "status"])


def downgrade() -> None:
    op.drop_index("ix_sms_messages_campaign_status", table_name="sms_messages")
    op.drop_index("ix_sms_messages_org_id", table_name="sms_messages")
    op.drop_table("sms_messages")
    op.drop_index("ix_sms_campaigns_org_created", table_name="sms_campaigns")
    op.drop_index("ix_sms_campaigns_org_id", table_name="sms_campaigns")
    op.drop_table("sms_campaigns")
