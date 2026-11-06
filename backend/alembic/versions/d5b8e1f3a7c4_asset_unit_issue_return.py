"""individual asset tracking phase 2: issue/return by unit

Expand-only. Nullable columns and one index, so existing rows are untouched and the previous
application image keeps working on this schema.

- asset_units.issue_date: the (client-local, possibly backdated) date the unit was issued; kept while
  the unit is issued/lost/absconded, cleared when it is back in the store.
- asset_unit_events.event_date / condition / cross_region: the business date of the event, the exact
  condition reported on return (good|fair|poor|damaged|lost) and the cross-region flag computed at issue.
- ix_asset_units_item_status: derived item counts group by (item_id, status).

Revision ID: d5b8e1f3a7c4
Revises: c9e1a3b5d7f2
Create Date: 2026-11-06 09:00:00.000000
"""

from alembic import op
import sqlalchemy as sa

revision = "d5b8e1f3a7c4"
down_revision = "c9e1a3b5d7f2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("asset_units", sa.Column("issue_date", sa.Date(), nullable=True))
    op.add_column("asset_unit_events", sa.Column("event_date", sa.Date(), nullable=True))
    op.add_column("asset_unit_events", sa.Column("condition", sa.String(), nullable=True))
    op.add_column("asset_unit_events", sa.Column("cross_region", sa.Boolean(), nullable=True))
    op.create_index("ix_asset_units_item_status", "asset_units", ["item_id", "status"])


def downgrade() -> None:
    op.drop_index("ix_asset_units_item_status", table_name="asset_units")
    op.drop_column("asset_unit_events", "cross_region")
    op.drop_column("asset_unit_events", "condition")
    op.drop_column("asset_unit_events", "event_date")
    op.drop_column("asset_units", "issue_date")
