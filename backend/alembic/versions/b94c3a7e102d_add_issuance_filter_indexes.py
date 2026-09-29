"""Add indexes for issuance recipient, item/status, and date filters."""
from alembic import op
import sqlalchemy as sa

revision = "b94c3a7e102d"
down_revision = "a83b2f6d901c"
branch_labels = None
depends_on = None

INDEXES = (
    ("ix_inventory_issuances_recipient", ["issued_to_type", "issued_to_id"]),
    ("ix_inventory_issuances_item_return_status", ["item_id", "return_status"]),
    ("ix_inventory_issuances_issue_date", ["issue_date"]),
)


def upgrade():
    existing = sa.inspect(op.get_bind()).get_indexes("inventory_issuances")
    for name, columns in INDEXES:
        if not any(index["column_names"] == columns for index in existing):
            op.create_index(name, "inventory_issuances", columns)


def downgrade():
    existing = {index["name"] for index in sa.inspect(op.get_bind()).get_indexes("inventory_issuances")}
    for name, _ in reversed(INDEXES):
        if name in existing:
            op.drop_index(name, table_name="inventory_issuances")
