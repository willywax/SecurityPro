"""individual asset tracking phase 1: region codes, regional stores, asset units

Expand-only. Every new constraint sits on a new nullable/defaulted column or a new table, so it cannot
fail on existing rows, and the previous application image keeps working on this schema.

Revision ID: c9e1a3b5d7f2
Revises: b8d2f0a4c6e1
Create Date: 2026-11-05 10:00:00.000000
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "c9e1a3b5d7f2"
down_revision = "b8d2f0a4c6e1"
branch_labels = None
depends_on = None

CODE_RE = "'^[A-Z]{2,4}$'"
UNIT_STATUSES = "('in_store','issued','damaged','lost','absconded','written_off')"


def _uuid(name, **kw):
    return sa.Column(name, postgresql.UUID(as_uuid=True), **kw)


def upgrade() -> None:
    # ── regions.region_code ───────────────────────────────────────────────────
    op.add_column("regions", sa.Column("region_code", sa.String(4), nullable=True))
    op.create_check_constraint("ck_regions_region_code", "regions", f"region_code ~ {CODE_RE}")
    op.create_index(
        "uq_regions_org_region_code", "regions", ["org_id", "region_code"],
        unique=True, postgresql_where=sa.text("region_code IS NOT NULL"),
    )

    # ── stores.region_id ──────────────────────────────────────────────────────
    op.add_column("stores", _uuid("region_id", nullable=True))
    op.create_foreign_key("fk_stores_region_id", "stores", "regions", ["region_id"], ["id"], ondelete="RESTRICT")
    op.create_index("ix_stores_region_id", "stores", ["region_id"])
    # One store per region. The "at most one central (regionless) store" rule is enforced in the API only,
    # because existing data is not known to satisfy it.
    op.create_index(
        "uq_stores_org_region", "stores", ["org_id", "region_id"],
        unique=True, postgresql_where=sa.text("region_id IS NOT NULL"),
    )

    # ── inventory_items.short_code / tracking_mode ────────────────────────────
    op.add_column("inventory_items", sa.Column("short_code", sa.String(4), nullable=True))
    op.add_column(
        "inventory_items",
        sa.Column("tracking_mode", sa.String(), nullable=False, server_default="bulk"),
    )
    op.create_check_constraint("ck_inventory_items_short_code", "inventory_items", f"short_code ~ {CODE_RE}")
    op.create_check_constraint(
        "ck_inventory_items_tracking_mode", "inventory_items", "tracking_mode IN ('individual','bulk')"
    )
    op.create_index(
        "uq_inventory_items_org_short_code", "inventory_items", ["org_id", "short_code"],
        unique=True, postgresql_where=sa.text("short_code IS NOT NULL"),
    )

    # ── asset_units ───────────────────────────────────────────────────────────
    op.create_table(
        "asset_units",
        _uuid("item_id", nullable=False),
        _uuid("store_id", nullable=False),
        sa.Column("series_region_code", sa.String(4), nullable=False),
        sa.Column("unit_code", sa.String(), nullable=False),
        sa.Column("serial_no", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(), nullable=False, server_default="in_store"),
        sa.Column("condition", sa.String(), nullable=False, server_default="good"),
        sa.Column("holder_type", sa.String(), nullable=True),
        _uuid("holder_id", nullable=True),
        sa.Column("size", sa.String(), nullable=True),
        sa.Column("manufacturer_serial", sa.String(), nullable=True),
        sa.Column("purchase_date", sa.Date(), nullable=True),
        sa.Column("unit_cost", sa.Numeric(14, 2), nullable=True),
        _uuid("replaces_unit_id", nullable=True),
        sa.Column("generation", sa.Integer(), nullable=False, server_default="1"),
        _uuid("id", nullable=False),
        _uuid("org_id", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True),
        _uuid("created_by", nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["item_id"], ["inventory_items.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["replaces_unit_id"], ["asset_units.id"], ondelete="RESTRICT"),
        sa.CheckConstraint(f"status IN {UNIT_STATUSES}", name="ck_asset_units_status"),
        sa.CheckConstraint("generation >= 1", name="ck_asset_units_generation"),
    )
    op.create_index("ix_asset_units_org_id", "asset_units", ["org_id"])
    op.create_index("ix_asset_units_item_id", "asset_units", ["item_id"])
    op.create_index("ix_asset_units_store_id", "asset_units", ["store_id"])
    op.create_index("ix_asset_units_status", "asset_units", ["status"])
    op.create_index("ix_asset_units_holder", "asset_units", ["holder_type", "holder_id"])
    # One LIVE unit per code per org; a written-off unit's code can be reused by a replacement.
    op.create_index(
        "uq_asset_units_org_code_live", "asset_units", ["org_id", "unit_code"],
        unique=True, postgresql_where=sa.text("status <> 'written_off'"),
    )
    op.create_index("uq_asset_units_org_code_generation", "asset_units", ["org_id", "unit_code", "generation"], unique=True)
    # A unit can be replaced only once.
    op.create_index(
        "uq_asset_units_replaces", "asset_units", ["replaces_unit_id"],
        unique=True, postgresql_where=sa.text("replaces_unit_id IS NOT NULL"),
    )

    # ── asset_unit_counters ───────────────────────────────────────────────────
    op.create_table(
        "asset_unit_counters",
        _uuid("org_id", nullable=False),
        _uuid("item_id", nullable=False),
        sa.Column("region_code", sa.String(4), nullable=False),
        sa.Column("last_serial", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True),
        sa.PrimaryKeyConstraint("org_id", "item_id", "region_code"),
        sa.ForeignKeyConstraint(["item_id"], ["inventory_items.id"], ondelete="RESTRICT"),
    )

    # ── asset_unit_events ─────────────────────────────────────────────────────
    op.create_table(
        "asset_unit_events",
        _uuid("id", nullable=False),
        _uuid("org_id", nullable=False),
        _uuid("unit_id", nullable=False),
        sa.Column("event_type", sa.String(), nullable=False),
        sa.Column("from_status", sa.String(), nullable=True),
        sa.Column("to_status", sa.String(), nullable=True),
        sa.Column("holder_type", sa.String(), nullable=True),
        _uuid("holder_id", nullable=True),
        _uuid("store_id", nullable=True),
        _uuid("actor_id", nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["unit_id"], ["asset_units.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_asset_unit_events_org_id", "asset_unit_events", ["org_id"])
    op.create_index("ix_asset_unit_events_unit_id", "asset_unit_events", ["unit_id"])


def downgrade() -> None:
    op.drop_table("asset_unit_events")
    op.drop_table("asset_unit_counters")
    op.drop_table("asset_units")

    op.drop_index("uq_inventory_items_org_short_code", table_name="inventory_items")
    op.drop_constraint("ck_inventory_items_tracking_mode", "inventory_items", type_="check")
    op.drop_constraint("ck_inventory_items_short_code", "inventory_items", type_="check")
    op.drop_column("inventory_items", "tracking_mode")
    op.drop_column("inventory_items", "short_code")

    op.drop_index("uq_stores_org_region", table_name="stores")
    op.drop_index("ix_stores_region_id", table_name="stores")
    op.drop_constraint("fk_stores_region_id", "stores", type_="foreignkey")
    op.drop_column("stores", "region_id")

    op.drop_index("uq_regions_org_region_code", table_name="regions")
    op.drop_constraint("ck_regions_region_code", "regions", type_="check")
    op.drop_column("regions", "region_code")
