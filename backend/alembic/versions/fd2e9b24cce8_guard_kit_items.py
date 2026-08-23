"""add guard kit items table

Revision ID: fd2e9b24cce8
Revises: k7f8a9b0c1d2
Create Date: 2026-08-23 00:00:00.000000
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "fd2e9b24cce8"
down_revision = "k7f8a9b0c1d2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "guard_kit_items",
        sa.Column("item_id",     postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("inventory_items.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("item_name",   sa.String(),  nullable=False),
        sa.Column("is_required", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("notes",       sa.Text(),    nullable=True),
        sa.Column("id",          postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("org_id",      postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at",  sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at",  sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True),
        sa.Column("created_by",  postgresql.UUID(as_uuid=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("org_id", "item_id", name="uq_guard_kit_items_org_item"),
    )
    op.create_index("ix_guard_kit_items_org_id", "guard_kit_items", ["org_id"])
    op.create_index("ix_guard_kit_items_item_id", "guard_kit_items", ["item_id"])


def downgrade() -> None:
    op.drop_table("guard_kit_items")
