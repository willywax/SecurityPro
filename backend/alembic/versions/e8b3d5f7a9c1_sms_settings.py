"""Organization SMS configuration."""
from alembic import op
import sqlalchemy as sa

revision = "e8b3d5f7a9c1"
down_revision = "e7a2c4f6b8d0"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("organizations", sa.Column("sms_settings", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("organizations", "sms_settings")
