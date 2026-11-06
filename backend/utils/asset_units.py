"""Rules for individually tracked asset units (codes, serial allocation, state checks, issue/return).

Pure functions where possible so they can be tested without a database. HTTPException is used for
rule violations so routers can call these directly.
"""
import re
from datetime import date, timedelta
from typing import Dict, Iterable, List, Optional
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
# Units that may be written off. An issued unit must first be returned or marked lost/absconded.
WRITE_OFF_FROM = ("in_store", "damaged", "lost", "absconded")
MIN_WRITE_OFF_REASON = 10
MAX_REGISTER_QUANTITY = 500
MAX_ISSUE_QUANTITY = 500

# Return condition reported by the receiver -> (new unit status, new unit.condition or None = unchanged).
# unit.condition only stores good|fair|poor, so "damaged" is stored as poor; the event keeps the exact value.
RETURN_CONDITIONS = ("good", "fair", "poor", "damaged", "lost")
RETURN_MAP = {
    "good": ("in_store", "good"),
    "fair": ("in_store", "fair"),
    "poor": ("damaged", "poor"),
    "damaged": ("damaged", "poor"),
    "lost": ("lost", None),
}
HOLDER_TYPES = ("employee", "site")
# Statuses in which a unit counts toward current_count / total_value (lost and absconded are no longer on hand).
OWNED_STATUSES = ("in_store", "issued", "damaged")

# Inventory/store/unit management: admin/director/hr write; zone managers read within their zones.
WRITE_ROLES = {"admin", "director", "hr"}
READ_ROLES = WRITE_ROLES | {"zone_manager"}
# Issuing and returning units (zone managers only for guards/stores in their zones). site_manager: never.
ISSUE_ROLES = WRITE_ROLES | {"zone_manager"}


def require_read_role(role: str) -> None:
    """Deny-by-default: site_manager (and any other role) gets 403."""
    if role not in READ_ROLES:
        raise HTTPException(status_code=403, detail="Not authorized to view stores or asset units")


def require_write_role(role: str) -> None:
    if role not in WRITE_ROLES:
        raise HTTPException(status_code=403, detail="Not authorized to manage stores or asset units")


def require_issue_role(role: str) -> None:
    if role not in ISSUE_ROLES:
        raise HTTPException(status_code=403, detail="Not authorized to issue or return asset units")


def require_abscond_role(role: str) -> None:
    """Marking units absconded, recovering lost/absconded units and offboard-with-units are admin/director/hr only."""
    if role not in WRITE_ROLES:
        raise HTTPException(status_code=403, detail="Only admin, director or hr can do this for asset units")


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
    if status == "issued":
        raise HTTPException(
            status_code=409,
            detail="An issued unit must be returned, or marked lost or absconded, before it can be written off",
        )
    if status not in WRITE_OFF_FROM:
        raise HTTPException(
            status_code=409,
            detail=f"Only in-store, damaged, lost or absconded units can be written off (this unit is {status})",
        )
    cleaned = (reason or "").strip()
    if len(cleaned) < MIN_WRITE_OFF_REASON:
        raise HTTPException(status_code=400, detail=f"A reason of at least {MIN_WRITE_OFF_REASON} characters is required")
    return cleaned


# ── Phase 2: issue / return rules (pure, offline-testable) ────────────────────

# Client-local dates can run ahead of the UTC server date (Tanzania is UTC+3, KI-19), so "future" means more than
# one day ahead of the server's UTC date. The client sends its local date; the server never defaults it.
FUTURE_TOLERANCE_DAYS = 1


def ensure_date_not_future(value: date, label: str, today: Optional[date] = None) -> None:
    today = today or date.today()
    if value > today + timedelta(days=FUTURE_TOLERANCE_DAYS):
        raise HTTPException(status_code=400, detail=f"{label} cannot be in the future")


def ensure_return_date_valid(return_date: date, issue_date: Optional[date], code: str, today: Optional[date] = None) -> None:
    ensure_date_not_future(return_date, "Return date", today)
    if issue_date is not None and return_date < issue_date:
        raise HTTPException(
            status_code=400,
            detail=f"Return date {return_date.isoformat()} is before the issue date {issue_date.isoformat()} of {code}",
        )


def clean_codes(raw: Iterable[str], label: str = "unit_codes", limit: int = MAX_ISSUE_QUANTITY) -> List[str]:
    """Strip + uppercase. An empty list, blanks, duplicates or too many codes are 400 (nothing is dropped silently)."""
    codes = [(c or "").strip().upper() for c in raw]
    if not codes:
        raise HTTPException(status_code=400, detail=f"{label} must list at least one unit code")
    if len(codes) > limit:
        raise HTTPException(status_code=400, detail=f"At most {limit} units per request")
    if any(not c for c in codes):
        raise HTTPException(status_code=400, detail="Unit codes cannot be blank")
    dupes = sorted({c for c in codes if codes.count(c) > 1})
    if dupes:
        raise HTTPException(status_code=400, detail=f"Duplicate unit codes: {', '.join(dupes)}")
    return codes


def ensure_issuable(units_by_code: Dict[str, object], codes: List[str]) -> None:
    """404 for unknown/invisible codes, then 409 naming every code that is not in_store. All or nothing."""
    missing = [c for c in codes if c not in units_by_code]
    if missing:
        raise HTTPException(status_code=404, detail=f"Unit not found or not available to you: {', '.join(missing)}")
    blocked = [f"{c} ({units_by_code[c].status})" for c in codes if units_by_code[c].status != "in_store"]
    if blocked:
        raise HTTPException(status_code=409, detail=f"These units cannot be issued, they are not in store: {', '.join(blocked)}")


def map_return_condition(condition: str, recovery: bool = False):
    """(new status, new unit.condition or None, event_type) for a reported return condition."""
    if condition not in RETURN_MAP:
        raise HTTPException(status_code=400, detail=f"condition must be one of: {', '.join(RETURN_CONDITIONS)}")
    status, unit_condition = RETURN_MAP[condition]
    if recovery:
        if condition == "lost":
            raise HTTPException(status_code=400, detail="A recovered unit cannot be reported lost; use good, fair, poor or damaged")
        return status, unit_condition, "recovered"
    return status, unit_condition, ("marked_lost" if status == "lost" else "returned")


def compute_cross_region(store_region_id, holder_region_id) -> bool:
    """True only when both regions are known and differ. A regionless (central) store or holder is never cross-region."""
    return store_region_id is not None and holder_region_id is not None and store_region_id != holder_region_id


def empty_unit_counts() -> Dict[str, int]:
    return {s: 0 for s in UNIT_STATUSES}


def derive_item_numbers(unit_counts: Dict[str, int], owned_value: float = 0.0) -> Dict[str, object]:
    """Count fields of an individually tracked item, derived from unit statuses (never stored).

    current_count = on hand (in_store + issued + damaged), issued_count = issued, available = in_store,
    written_off_count = written_off. lost/absconded are shown separately and are in none of the above.
    registered_count is every unit row, so it always equals sum(unit_counts.values()).
    total_value covers the same statuses as current_count.
    """
    counts = {**empty_unit_counts(), **unit_counts}
    return {
        "unit_counts": counts,
        "registered_count": sum(counts.values()),
        "current_count": sum(counts[s] for s in OWNED_STATUSES),
        "issued_count": counts["issued"],
        "available_count": counts["in_store"],
        "written_off_count": counts["written_off"],
        "total_value": owned_value,
    }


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
