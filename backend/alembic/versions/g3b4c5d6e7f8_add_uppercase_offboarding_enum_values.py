"""Add uppercase offboarding enum values.

Revision ID: g3b4c5d6e7f8
Revises: f2a3b4c5d6e7
Create Date: 2026-06-03
"""
from alembic import op

revision = "g3b4c5d6e7f8"
down_revision = "f2a3b4c5d6e7"
branch_labels = None
depends_on = None


def upgrade():
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE availability_status ADD VALUE IF NOT EXISTS 'AVAILABLE'")
        op.execute("ALTER TYPE availability_status ADD VALUE IF NOT EXISTS 'ALLOCATED'")
        op.execute("ALTER TYPE departure_reason ADD VALUE IF NOT EXISTS 'RESIGNED'")
        op.execute("ALTER TYPE departure_reason ADD VALUE IF NOT EXISTS 'TERMINATED'")
        op.execute("ALTER TYPE departure_reason ADD VALUE IF NOT EXISTS 'CONTRACT_EXPIRED'")
        op.execute("ALTER TYPE departure_reason ADD VALUE IF NOT EXISTS 'ABSCONDED'")
        op.execute("ALTER TYPE departure_reason ADD VALUE IF NOT EXISTS 'OTHER'")


def downgrade():
    # PostgreSQL enum value removal is not supported without rebuilding the type.
    pass
