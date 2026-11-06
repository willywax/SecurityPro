"""Inventory management models - replaces individual asset tracking."""
import uuid
from sqlalchemy import (
    Column, String, Text, Date, Boolean, Integer, Float, ForeignKey, Numeric, BigInteger, DateTime, Index, text, func,
)
from sqlalchemy.orm import relationship
from sqlalchemy.dialects.postgresql import UUID
from models.base import Base, BaseModel


class AssetType(BaseModel):
    """Predefined and custom asset category types."""
    __tablename__ = "asset_types"

    type_name = Column(String, nullable=False)
    description = Column(String, nullable=True)
    is_custom = Column(Boolean, default=True, nullable=False)
    status = Column(String, default="active", nullable=False)  # active|inactive

    inventory_items = relationship("InventoryItem", back_populates="asset_type")


class Store(BaseModel):
    """Central inventory store."""
    __tablename__ = "stores"
    __table_args__ = (
        Index("uq_stores_org_region", "org_id", "region_id", unique=True, postgresql_where=text("region_id IS NOT NULL")),
    )

    store_name = Column(String, nullable=False)
    location = Column(String, nullable=True)
    address = Column(String, nullable=True)
    manager_id = Column(UUID(as_uuid=True), ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    phone = Column(String, nullable=True)
    notes = Column(String, nullable=True)
    status = Column(String, default="active", nullable=False)
    # One store per region; NULL = central store (out of every zone).
    region_id = Column(UUID(as_uuid=True), ForeignKey("regions.id", ondelete="RESTRICT"), nullable=True, index=True)

    manager = relationship("Employee", foreign_keys=[manager_id])
    inventory_items = relationship("InventoryItem", back_populates="store")


class InventoryItem(BaseModel):
    """A type of item held in the store (e.g. 'AK-47 Rifle', 'Security Uniform S')."""
    __tablename__ = "inventory_items"
    __table_args__ = (
        Index("uq_inventory_items_org_short_code", "org_id", "short_code", unique=True,
              postgresql_where=text("short_code IS NOT NULL")),
    )

    store_id = Column(UUID(as_uuid=True), ForeignKey("stores.id", ondelete="CASCADE"), nullable=False, index=True)
    asset_type_id = Column(UUID(as_uuid=True), ForeignKey("asset_types.id", ondelete="RESTRICT"), nullable=False, index=True)
    item_name = Column(String, nullable=False)
    description = Column(String, nullable=True)
    unit_cost = Column(Float, nullable=True)
    current_count = Column(Integer, default=0, nullable=False)
    issued_count = Column(Integer, default=0, nullable=False)
    written_off_count = Column(Integer, default=0, nullable=False)
    notes = Column(Text, nullable=True)
    status = Column(String, default="active", nullable=False)
    # Individual tracking (see AssetUnit). short_code: 2-4 uppercase letters, unique per org.
    short_code = Column(String(4), nullable=True)
    tracking_mode = Column(String, default="bulk", nullable=False, server_default="bulk")  # individual|bulk

    store = relationship("Store", back_populates="inventory_items")
    asset_type = relationship("AssetType", back_populates="inventory_items")
    transactions = relationship("InventoryTransaction", back_populates="item", cascade="all, delete-orphan")
    issuances = relationship("InventoryIssuance", back_populates="item", cascade="all, delete-orphan")
    write_offs = relationship("WrittenOffRegister", back_populates="item", cascade="all, delete-orphan")


class InventoryTransaction(BaseModel):
    """Full ledger of every stock movement."""
    __tablename__ = "inventory_transactions"

    item_id = Column(UUID(as_uuid=True), ForeignKey("inventory_items.id", ondelete="CASCADE"), nullable=False, index=True)
    transaction_type = Column(String, nullable=False)   # receive|issue|return|write_off|adjustment
    quantity = Column(Integer, nullable=False)
    direction = Column(String, nullable=False)           # in|out
    reference_type = Column(String, nullable=True)       # employee|site|supplier|adjustment
    reference_id = Column(UUID(as_uuid=True), nullable=True)
    reference_name = Column(String, nullable=True)
    issued_by = Column(UUID(as_uuid=True), ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    transaction_date = Column(Date, nullable=False)
    notes = Column(Text, nullable=True)

    item = relationship("InventoryItem", back_populates="transactions")


class InventoryIssuance(BaseModel):
    """Tracks each issuance of items to an employee or site."""
    __tablename__ = "inventory_issuances"

    item_id = Column(UUID(as_uuid=True), ForeignKey("inventory_items.id", ondelete="CASCADE"), nullable=False, index=True)
    issued_to_type = Column(String, nullable=False)      # employee|site
    issued_to_id = Column(UUID(as_uuid=True), nullable=True)
    issued_to_name = Column(String, nullable=False)      # snapshot at time of issue
    quantity_issued = Column(Integer, nullable=False)
    issue_date = Column(Date, nullable=False)
    expected_return_date = Column(Date, nullable=True)
    actual_return_date = Column(Date, nullable=True)
    quantity_returned = Column(Integer, default=0, nullable=False)
    issue_condition = Column(String, nullable=False)     # good|fair|poor
    return_condition = Column(String, nullable=True)     # good|fair|poor|damaged|lost
    issued_by = Column(UUID(as_uuid=True), ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    return_received_by = Column(UUID(as_uuid=True), ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    status = Column(String, default="active", nullable=False)  # active|partially_returned|fully_returned|lost
    notes = Column(Text, nullable=True)
    absconded = Column(Boolean, default=False, nullable=False, server_default="false")
    absconded_notes = Column(Text, nullable=True)
    return_status = Column(String, default="pending", nullable=False, server_default="pending")  # pending|partially_returned|fully_returned|lost|absconded

    item = relationship("InventoryItem", back_populates="issuances")
    write_offs = relationship(
        "WrittenOffRegister",
        back_populates="reference_issuance",
        foreign_keys="WrittenOffRegister.reference_issuance_id",
    )


class AssetUnit(BaseModel):
    """One physical, individually tracked unit (e.g. a rifle). History keys on id, never on unit_code."""
    __tablename__ = "asset_units"
    __table_args__ = (
        Index("ix_asset_units_status", "status"),
        Index("ix_asset_units_holder", "holder_type", "holder_id"),
        Index("ix_asset_units_item_status", "item_id", "status"),
        # One LIVE unit per code per org; a written-off unit's code can be reused by a replacement.
        Index("uq_asset_units_org_code_live", "org_id", "unit_code", unique=True,
              postgresql_where=text("status <> 'written_off'")),
        Index("uq_asset_units_org_code_generation", "org_id", "unit_code", "generation", unique=True),
        Index("uq_asset_units_replaces", "replaces_unit_id", unique=True,
              postgresql_where=text("replaces_unit_id IS NOT NULL")),
    )

    item_id = Column(UUID(as_uuid=True), ForeignKey("inventory_items.id", ondelete="RESTRICT"), nullable=False, index=True)
    store_id = Column(UUID(as_uuid=True), ForeignKey("stores.id", ondelete="RESTRICT"), nullable=False, index=True)
    series_region_code = Column(String(4), nullable=False)
    unit_code = Column(String, nullable=False)           # SHORT-REGION-0001 (reused by replacements)
    serial_no = Column(Integer, nullable=False)          # numeric part of unit_code
    status = Column(String, default="in_store", nullable=False, server_default="in_store")
    # in_store|issued|damaged|lost|absconded|written_off
    condition = Column(String, default="good", nullable=False, server_default="good")  # good|fair|poor
    holder_type = Column(String, nullable=True)          # employee|site (Phase 2); no FK, polymorphic
    holder_id = Column(UUID(as_uuid=True), nullable=True)
    size = Column(String, nullable=True)
    manufacturer_serial = Column(String, nullable=True)
    purchase_date = Column(Date, nullable=True)
    unit_cost = Column(Numeric(14, 2), nullable=True)
    replaces_unit_id = Column(UUID(as_uuid=True), ForeignKey("asset_units.id", ondelete="RESTRICT"), nullable=True)
    generation = Column(Integer, default=1, nullable=False, server_default="1")
    # Phase 2: client-local issue date; kept while issued/lost/absconded, cleared once back in the store.
    issue_date = Column(Date, nullable=True)


class AssetUnitCounter(Base):
    """Per (org, item, series region) serial counter; allocated by one atomic upsert, never max+1."""
    __tablename__ = "asset_unit_counters"

    org_id = Column(UUID(as_uuid=True), primary_key=True)
    item_id = Column(UUID(as_uuid=True), ForeignKey("inventory_items.id", ondelete="RESTRICT"), primary_key=True)
    region_code = Column(String(4), primary_key=True)
    last_serial = Column(BigInteger, nullable=False, default=0, server_default="0")
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class AssetUnitEvent(Base):
    """Append-only history of a unit."""
    __tablename__ = "asset_unit_events"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    unit_id = Column(UUID(as_uuid=True), ForeignKey("asset_units.id", ondelete="RESTRICT"), nullable=False, index=True)
    # registered|replacement_registered|replaced|issued|returned|marked_lost|absconded|recovered|written_off
    event_type = Column(String, nullable=False)
    event_date = Column(Date, nullable=True)             # business date (issue/return date as the client saw it)
    condition = Column(String, nullable=True)            # exact return condition: good|fair|poor|damaged|lost
    cross_region = Column(Boolean, nullable=True)        # set on issue: issuing store region != holder region
    from_status = Column(String, nullable=True)
    to_status = Column(String, nullable=True)
    holder_type = Column(String, nullable=True)
    holder_id = Column(UUID(as_uuid=True), nullable=True)
    store_id = Column(UUID(as_uuid=True), ForeignKey("stores.id", ondelete="RESTRICT"), nullable=True)
    actor_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class GuardKitItem(BaseModel):
    """Defines the standard set of inventory items every guard should hold."""
    __tablename__ = "guard_kit_items"

    item_id = Column(UUID(as_uuid=True), ForeignKey("inventory_items.id", ondelete="RESTRICT"), nullable=False, index=True)
    item_name = Column(String, nullable=False)  # snapshot at time item was added to the kit
    is_required = Column(Boolean, default=True, nullable=False)
    notes = Column(Text, nullable=True)


class WrittenOffRegister(BaseModel):
    """Permanent log of all write-offs."""
    __tablename__ = "written_off_register"

    item_id = Column(UUID(as_uuid=True), ForeignKey("inventory_items.id", ondelete="CASCADE"), nullable=False, index=True)
    quantity = Column(Integer, nullable=False)
    write_off_date = Column(Date, nullable=False)
    reason = Column(String, nullable=False)              # damaged|lost|expired|obsolete|other
    reason_details = Column(Text, nullable=False)
    written_off_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reference_issuance_id = Column(UUID(as_uuid=True), ForeignKey("inventory_issuances.id", ondelete="SET NULL"), nullable=True)

    item = relationship("InventoryItem", back_populates="write_offs")
    reference_issuance = relationship(
        "InventoryIssuance",
        back_populates="write_offs",
        foreign_keys=[reference_issuance_id],
    )
