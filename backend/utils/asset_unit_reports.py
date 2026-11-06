"""Code-level reporting for individually tracked asset units (Phase 3, read-only).

Used by routers/reports.py (employee asset reconciliation), routers/issuances.py (summary tiles),
routers/dashboard.py (outstanding assets) and routers/store.py. Pure helpers at the top are offline-testable;
every DB function filters org_id and batches its lookups.

Placement rules (who "owns" a unit for scoping):
- issued units: the HOLDER's region/zone (employee or site), not the store's;
- absconded units: the holder's zone (the holder is kept on the unit);
- lost units: the holder is cleared on return, so the unit's STORE zone (a central store has no zone).
"""
from datetime import date
from typing import Dict, Iterable, List, Optional, Sequence, Tuple
from uuid import UUID

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.employee import Employee
from models.enums import ACTIVE_EMPLOYMENT_STATUSES
from models.inventory import AssetUnit, AssetUnitEvent, InventoryItem, Store
from models.site import Site
from models.zone import Region, Zone
from utils.asset_units import TRACKING_INDIVIDUAL


# ── Pure helpers ──────────────────────────────────────────────────────────────

def code_sort_key(code: str):
    """SHORT-REGION-0001 sorts by prefix, region, then the numeric serial (so 10000 follows 9999)."""
    prefix, _, serial = (code or "").rpartition("-")
    return (prefix, int(serial) if serial.isdigit() else 0, code or "")


def group_unit_codes(rows: Iterable[dict]) -> Dict[Tuple[UUID, UUID], dict]:
    """(holder_id, item_id) -> {"units": [{"code", "size"}], "issue_date": earliest date or None}. Codes sorted."""
    grouped: Dict[Tuple[UUID, UUID], dict] = {}
    for row in rows:
        entry = grouped.setdefault((row["holder_id"], row["item_id"]), {"units": [], "issue_date": None})
        entry["units"].append({"code": row["unit_code"], "size": row.get("size")})
        issued = row.get("issue_date")
        if issued is not None and (entry["issue_date"] is None or issued < entry["issue_date"]):
            entry["issue_date"] = issued
    for entry in grouped.values():
        entry["units"].sort(key=lambda u: code_sort_key(u["code"]))
    return grouped


def format_unit_cell(units: Sequence[dict]) -> str:
    """'RIF-DSM-0001 (L), RIF-DSM-0002' for report cells and CSV."""
    return ", ".join(f"{u['code']} ({u['size']})" if u.get("size") else u["code"] for u in units)


# Which unit statuses an issuances-page "return status" filter shows (mirrors the bulk meaning of the filter).
_RETURN_FILTER_STATUSES = {"active": ["issued"], "all": ["issued"], "returned": [], "lost": ["lost"], "absconded": ["absconded"]}


def statuses_for_return_filter(return_status: Optional[str], status_filter: Optional[str] = None) -> List[str]:
    """Unit statuses counted for an issuances filter. The issuance `status` filter only matches 'active'
    (units have no partially_returned/fully_returned states), so any other value hides units."""
    if status_filter not in (None, "", "all", "active"):
        return []
    return list(_RETURN_FILTER_STATUSES.get(return_status or "all", ["issued"]))


def unit_csv_sections(report: dict) -> List[List[str]]:
    """Extra CSV rows (blank-separated sections) for the former-employee and lost/absconded unit sections.
    Empty sections are skipped so reports without individual items keep their old CSV shape."""
    rows: List[List[str]] = []
    former = report.get("former_employee_units") or []
    if former:
        rows += [[], ["Issued to former employees"],
                 ["Guard No", "Name", "Phone", "Employment status", "Region", "Zone", "Unit codes"]]
        for emp in former:
            rows.append([emp["guard_no"], f"{emp['first_name']} {emp['last_name']}", emp["phone_1"], emp["employment_status"],
                         emp["region_name"], emp["zone_name"],
                         "; ".join(f"{u['item_name']}: {u['unit_code']}" + (f" ({u['size']})" if u.get("size") else "") for u in emp["units"])])
    lost = report.get("lost_absconded_units") or []
    if lost:
        rows += [[], ["Lost and absconded units"],
                 ["Unit code", "Item", "Size", "Status", "Holder", "Store", "Region", "Zone", "Date"]]
        for u in lost:
            rows.append([u["unit_code"], u["item_name"], u.get("size") or "", u["status"], u.get("holder_name") or "",
                         u.get("store_name") or "", u.get("region_name") or "", u.get("zone_name") or "", u.get("event_date") or ""])
    return rows


# ── Report data (reconciliation) ──────────────────────────────────────────────

def _employment_value(status) -> str:
    return getattr(status, "value", status) or ""


async def load_unit_report(
    db: AsyncSession, org_id: UUID, *, zone_id: UUID, region_id: Optional[UUID],
    item_ids: Sequence[UUID], active_employee_ids: Sequence[UUID],
) -> dict:
    """Unit data for the reconciliation report. The caller has already validated zone/region access.

    held:            (employee_id, item_id) -> codes, for the given active/rehired employees only
    former_employees: issued units whose holder is NOT active/rehired, holder in the selected zone/region
    lost_absconded:  lost units placed by their store's zone, absconded units by the holder's zone
    individual_item_ids: which selected items are individually tracked
    """
    items = {i.id: i for i in (await db.execute(
        select(InventoryItem).where(
            InventoryItem.org_id == org_id, InventoryItem.id.in_(list(item_ids)),
            InventoryItem.tracking_mode == TRACKING_INDIVIDUAL,
        )
    )).scalars().all()}
    result = {"individual_item_ids": list(items), "held": {}, "former_employees": [], "lost_absconded": []}
    if not items:
        return result
    ids = list(items)

    if active_employee_ids:
        rows = (await db.execute(
            select(AssetUnit.holder_id, AssetUnit.item_id, AssetUnit.unit_code, AssetUnit.size, AssetUnit.issue_date)
            .where(AssetUnit.org_id == org_id, AssetUnit.status == "issued", AssetUnit.holder_type == "employee",
                   AssetUnit.holder_id.in_(list(active_employee_ids)), AssetUnit.item_id.in_(ids))
        )).all()
        result["held"] = group_unit_codes(dict(r._mapping) for r in rows)

    def in_area(region_col):
        cond = [Region.org_id == org_id, Region.zone_id == zone_id]
        if region_id:
            cond.append(Region.id == region_id)
        return and_(Region.id == region_col, *cond)

    # Issued to former employees (holder's zone).
    former_rows = (await db.execute(
        select(AssetUnit.id, AssetUnit.unit_code, AssetUnit.size, AssetUnit.item_id, AssetUnit.issue_date,
               Employee.id.label("employee_id"), Employee.employee_id.label("employee_code"), Employee.guard_no,
               Employee.first_name, Employee.last_name, Employee.phone_1, Employee.employment_status,
               Region.region_name, Zone.zone_name)
        .select_from(AssetUnit)
        .join(Employee, and_(Employee.id == AssetUnit.holder_id, Employee.org_id == org_id))
        .join(Region, in_area(Employee.region_id))
        .join(Zone, and_(Zone.id == Region.zone_id, Zone.org_id == org_id))
        .where(AssetUnit.org_id == org_id, AssetUnit.status == "issued", AssetUnit.holder_type == "employee",
               AssetUnit.item_id.in_(ids), Employee.employment_status.notin_(list(ACTIVE_EMPLOYMENT_STATUSES)))
    )).mappings().all()
    by_employee: Dict[UUID, dict] = {}
    for r in former_rows:
        emp = by_employee.setdefault(r["employee_id"], {
            "employee_id": str(r["employee_id"]), "employee_code": r["employee_code"], "guard_no": r["guard_no"] or "",
            "first_name": r["first_name"], "last_name": r["last_name"], "phone_1": r["phone_1"] or "",
            "employment_status": _employment_value(r["employment_status"]),
            "region_name": r["region_name"], "zone_name": r["zone_name"], "units": [],
        })
        emp["units"].append({
            "unit_id": str(r["id"]), "unit_code": r["unit_code"], "item_id": str(r["item_id"]),
            "item_name": items[r["item_id"]].item_name, "size": r["size"],
            "issue_date": r["issue_date"].isoformat() if r["issue_date"] else None,
        })
    for emp in by_employee.values():
        emp["units"].sort(key=lambda u: (u["item_name"], code_sort_key(u["unit_code"])))
    result["former_employees"] = sorted(
        by_employee.values(), key=lambda e: (e["region_name"], e["last_name"], e["first_name"], e["employee_id"]))

    # Absconded (holder kept: holder's zone) and lost (holder cleared: the store's zone).
    holder_region = func.coalesce(Employee.region_id, Site.region_id)
    absconded_rows = (await db.execute(
        select(AssetUnit.id, AssetUnit.unit_code, AssetUnit.size, AssetUnit.item_id, AssetUnit.issue_date, AssetUnit.status,
               AssetUnit.holder_type, Employee.first_name, Employee.last_name, Site.site_name,
               Store.store_name, Region.region_name, Zone.zone_name)
        .select_from(AssetUnit)
        .join(Store, and_(Store.id == AssetUnit.store_id, Store.org_id == org_id))
        .outerjoin(Employee, and_(AssetUnit.holder_type == "employee", Employee.id == AssetUnit.holder_id, Employee.org_id == org_id))
        .outerjoin(Site, and_(AssetUnit.holder_type == "site", Site.id == AssetUnit.holder_id, Site.org_id == org_id))
        .join(Region, in_area(holder_region))
        .join(Zone, and_(Zone.id == Region.zone_id, Zone.org_id == org_id))
        .where(AssetUnit.org_id == org_id, AssetUnit.status == "absconded", AssetUnit.item_id.in_(ids))
    )).mappings().all()
    lost_rows = (await db.execute(
        select(AssetUnit.id, AssetUnit.unit_code, AssetUnit.size, AssetUnit.item_id, AssetUnit.issue_date, AssetUnit.status,
               AssetUnit.holder_type, Store.store_name, Region.region_name, Zone.zone_name)
        .select_from(AssetUnit)
        .join(Store, and_(Store.id == AssetUnit.store_id, Store.org_id == org_id))
        .join(Region, in_area(Store.region_id))
        .join(Zone, and_(Zone.id == Region.zone_id, Zone.org_id == org_id))
        .where(AssetUnit.org_id == org_id, AssetUnit.status == "lost", AssetUnit.item_id.in_(ids))
    )).mappings().all()

    unit_ids = [r["id"] for r in absconded_rows] + [r["id"] for r in lost_rows]
    event_dates: Dict[UUID, Optional[date]] = {}
    if unit_ids:
        events = (await db.execute(
            select(AssetUnitEvent.unit_id, AssetUnitEvent.event_date, AssetUnitEvent.created_at)
            .where(AssetUnitEvent.org_id == org_id, AssetUnitEvent.unit_id.in_(unit_ids),
                   AssetUnitEvent.event_type.in_(["absconded", "marked_lost"]))
            .order_by(AssetUnitEvent.created_at)
        )).all()
        for unit_id, event_date, created_at in events:      # later events overwrite earlier ones
            event_dates[unit_id] = event_date or (created_at.date() if created_at else None)

    out = []
    for r in list(absconded_rows) + list(lost_rows):
        holder_name = None
        if "first_name" in r and (r["first_name"] or r["last_name"]):
            holder_name = f"{r['first_name'] or ''} {r['last_name'] or ''}".strip()
        elif "site_name" in r:
            holder_name = r["site_name"]
        when = event_dates.get(r["id"])
        out.append({
            "unit_id": str(r["id"]), "unit_code": r["unit_code"], "item_id": str(r["item_id"]),
            "item_name": items[r["item_id"]].item_name, "size": r["size"], "status": r["status"],
            "holder_type": r["holder_type"], "holder_name": holder_name, "store_name": r["store_name"],
            "region_name": r["region_name"], "zone_name": r["zone_name"],
            "issue_date": r["issue_date"].isoformat() if r["issue_date"] else None,
            "event_date": when.isoformat() if when else None,
        })
    out.sort(key=lambda u: (u["status"], u["item_name"], code_sort_key(u["unit_code"])))
    result["lost_absconded"] = out
    return result


# ── Totals (issuances page, dashboard) ────────────────────────────────────────

async def issued_unit_summary(
    db: AsyncSession, org_id: UUID, allowed_zone_ids: Optional[List[UUID]], *,
    issued_to_type: str = "all", item_id: Optional[UUID] = None, zone_id: Optional[UUID] = None,
    region_id: Optional[UUID] = None, asset_type_id: Optional[UUID] = None, return_status: str = "all",
    status_filter: Optional[str] = None, date_from: Optional[date] = None, date_to: Optional[date] = None,
) -> Tuple[int, float]:
    """(units, value) outstanding under the issuances-page filters.

    Same geography as the bulk issuances: the holder's region/zone (lost units: the store's, the holder is cleared).
    allowed_zone_ids None = full access, [] = nothing. Value = unit cost, else the item's cost, else 0.
    """
    statuses = statuses_for_return_filter(return_status, status_filter)
    if not statuses or allowed_zone_ids == []:
        return 0, 0.0
    by_store = statuses == ["lost"]
    region_expr = Store.region_id if by_store else func.coalesce(Employee.region_id, Site.region_id)
    value = func.coalesce(AssetUnit.unit_cost, InventoryItem.unit_cost, 0)
    query = (
        select(func.count(AssetUnit.id), func.coalesce(func.sum(value), 0))
        .select_from(AssetUnit)
        .join(InventoryItem, and_(InventoryItem.id == AssetUnit.item_id, InventoryItem.org_id == org_id))
        .join(Store, and_(Store.id == AssetUnit.store_id, Store.org_id == org_id))
        .outerjoin(Employee, and_(AssetUnit.holder_type == "employee", Employee.id == AssetUnit.holder_id, Employee.org_id == org_id))
        .outerjoin(Site, and_(AssetUnit.holder_type == "site", Site.id == AssetUnit.holder_id, Site.org_id == org_id))
        .outerjoin(Region, and_(Region.id == region_expr, Region.org_id == org_id))
        .where(AssetUnit.org_id == org_id, AssetUnit.status.in_(statuses))
    )
    if issued_to_type in ("employee", "site"):
        query = query.where(AssetUnit.holder_type == issued_to_type)
    if item_id:
        query = query.where(AssetUnit.item_id == item_id)
    if asset_type_id:
        query = query.where(InventoryItem.asset_type_id == asset_type_id)
    if zone_id:
        query = query.where(Region.zone_id == zone_id)
    if region_id:
        query = query.where(Region.id == region_id)
    if allowed_zone_ids is not None:
        query = query.where(Region.zone_id.in_(allowed_zone_ids))
    if date_from:
        query = query.where(AssetUnit.issue_date >= date_from)
    if date_to:
        query = query.where(AssetUnit.issue_date <= date_to)
    count, total = (await db.execute(query)).one()
    return int(count or 0), float(total or 0)
