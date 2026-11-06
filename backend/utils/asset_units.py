"""Rules for individually tracked asset units (codes, serial allocation, state checks).

Pure functions where possible so they can be tested without a database. HTTPException is used for
rule violations so routers can call these directly.
"""
import re
from typing import Optional
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

CODE_RE = re.compile(r"^[A-Z]{2,4}$")

TRACKING_INDIVIDUAL = "individual"
TRACKING_BULK = "bulk"
TRACKING_MODES = {TRACKING_INDIVIDUAL, TRACKING_BULK}

UNIT_STATUSES = ("in_store", "issued", "damaged", "lost", "absconded", "written_off")
UNIT_CONDITIONS = ("good", "fair", "poor")
# Units that may be written off in Phase 1 (issued/lost/absconded units need the Phase 2 flows).
WRITE_OFF_FROM = ("in_store", "damaged")
MIN_WRITE_OFF_REASON = 10
MAX_REGISTER_QUANTITY = 500

# Inventory/store/unit management: admin/director/hr write; zone managers read within their zones.
WRITE_ROLES = {"admin", "director", "hr"}
READ_ROLES = WRITE_ROLES | {"zone_manager"}


def require_read_role(role: str) -> None:
    """Deny-by-default: site_manager (and any other role) gets 403."""
    if role not in READ_ROLES:
        raise HTTPException(status_code=403, detail="Not authorized to view stores or asset units")


def require_write_role(role: str) -> None:
    if role not in WRITE_ROLES:
        raise HTTPException(status_code=403, detail="Not authorized to manage stores or asset units")


def normalize_code(raw: Optional[str], label: str) -> Optional[str]:
    """Strip + uppercase, then require 2-4 letters. None stays None."""
    if raw is None:
        return None
    value = raw.strip().upper()
    if not CODE_RE.match(value):
        raise HTTPException(status_code=400, detail=f"{label} must be 2-4 letters (A-Z)")
    return value


def format_unit_code(short_code: str, region_code: str, serial: int) -> str:
    """SHORT-REGION-0001. Four digits, growing to five after 9999 (no truncation)."""
    return f"{short_code}-{region_code}-{serial:04d}"


def ensure_count_based(item) -> None:
    """Count-based flows (receive/issue/return/write-off/adjust) are for bulk items only."""
    if getattr(item, "tracking_mode", TRACKING_BULK) == TRACKING_INDIVIDUAL:
        raise HTTPException(
            status_code=409,
            detail="This item is tracked individually; use unit registration instead of stock counts",
        )


def ensure_can_switch_to_individual(item, has_issuances: bool) -> None:
    """Only an item with zero stock and no issuance history may become individually tracked."""
    if item.current_count != 0 or item.issued_count != 0:
        raise HTTPException(status_code=409, detail="Item still has stock; it can only be tracked individually when stock is zero")
    if has_issuances:
        raise HTTPException(status_code=409, detail="Item has issuance history; it cannot be switched to individual tracking")
    if not item.short_code:
        raise HTTPException(status_code=409, detail="Set a short code before switching to individual tracking")


def ensure_replacement_allowed(old_status: str, is_latest_generation: bool, already_replaced: bool) -> None:
    """A replacement may reuse a code only if the old unit is written off, newest, and not yet replaced."""
    if old_status != "written_off":
        raise HTTPException(status_code=409, detail="Only a written-off unit can be replaced")
    if already_replaced or not is_latest_generation:
        raise HTTPException(status_code=409, detail="This unit has already been replaced")


def ensure_write_off_allowed(status: str, reason: Optional[str]) -> str:
    if status not in WRITE_OFF_FROM:
        raise HTTPException(
            status_code=409,
            detail=f"Only units that are in store or damaged can be written off (this unit is {status})",
        )
    cleaned = (reason or "").strip()
    if len(cleaned) < MIN_WRITE_OFF_REASON:
        raise HTTPException(status_code=400, detail=f"A reason of at least {MIN_WRITE_OFF_REASON} characters is required")
    return cleaned


_ALLOCATE_SQL = text(
    """
    INSERT INTO asset_unit_counters (org_id, item_id, region_code, last_serial)
    VALUES (:org_id, :item_id, :region_code, :n)
    ON CONFLICT (org_id, item_id, region_code)
    DO UPDATE SET last_serial = asset_unit_counters.last_serial + EXCLUDED.last_serial,
                  updated_at = now()
    RETURNING last_serial
    """
)


async def allocate_serial_block(db: AsyncSession, org_id: UUID, item_id: UUID, region_code: str, n: int) -> int:
    """Reserve n consecutive serials in one atomic statement and return the FIRST one.

    The upsert row-locks the counter until the surrounding transaction ends, so concurrent
    registrations for the same series serialize, and a rollback also rolls the counter back
    (no gaps, no duplicates). Never use max()+1.
    """
    if n < 1:
        raise ValueError("n must be >= 1")
    last = (await db.execute(
        _ALLOCATE_SQL, {"org_id": org_id, "item_id": item_id, "region_code": region_code, "n": n}
    )).scalar_one()
    return int(last) - n + 1
