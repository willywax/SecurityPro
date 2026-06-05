"""Add absconded and return_status fields to inventory_issuances.

Revision ID: h4c5d6e7f8a9
Revises: g3b4c5d6e7f8
Create Date: 2026-06-03
"""
import sqlalchemy as sa
from alembic import op

revision = "h4c5d6e7f8a9"
down_revision = "g3b4c5d6e7f8"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("inventory_issuances", sa.Column("absconded", sa.Boolean(), nullable=False, server_default="false"))
    op.add_column("inventory_issuances", sa.Column("absconded_notes", sa.Text(), nullable=True))
    op.add_column("inventory_issuances", sa.Column("return_status", sa.String(), nullable=False, server_default="pending"))

    # Backfill return_status from existing status values
    op.execute("""
        UPDATE inventory_issuances
        SET return_status = CASE
            WHEN status = 'fully_returned' THEN 'fully_returned'
            WHEN status = 'partially_returned' THEN 'partially_returned'
            WHEN status = 'lost' THEN 'lost'
            ELSE 'pending'
        END
    """)


def downgrade():
    op.drop_column("inventory_issuances", "return_status")
    op.drop_column("inventory_issuances", "absconded_notes")
    op.drop_column("inventory_issuances", "absconded")
