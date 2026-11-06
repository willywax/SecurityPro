"""Database operations for issuing, returning and absconding individually tracked units (Phase 2).

Shared by routers/asset_units.py, the employee bulk-return and the offboard flow so every path applies the same
rules. Every function: filters org_id, locks the unit rows (SELECT ... FOR UPDATE ORDER BY id, so two overlapping
multi-unit requests cannot deadlock and exactly one wins a contested unit), validates EVERYTHING before the first
write, and leaves committing to the caller (one transaction per request: all or nothing).
"""
from dataclasses import dataclass
from datetime import date
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.employee import Employee
from models.enums import EmploymentStatus
from models.inventory import AssetUnit, AssetUnitEvent, InventoryItem, Store
from models.site import Site
from models.zone import Region
from utils.asset_units import (
    HOLDER_TYPES, OWNED_STATUSES, UNIT_CONDITIONS, WRITE_ROLES, clean_codes, compute_cross_region, derive_item_numbers,
    ensure_date_not_future, ensure_issuable, ensure_return_date_valid, map_return_condition,
    require_abscond_role, require_issue_role,
)


# ── Scope helpers ─────────────────────────────────────────────────────────────

async def zone_ids_by_region(db: AsyncSession, org_id: UUID, region_ids: Iterable[Optional[UUID]]) -> Dict[UUID, UUID]:
    ids = {r for r in region_ids if r is not None}
    if not ids:
        return {}
    rows = await db.execute(select(Region.id, Region.zone_id).where(Region.org_id == org_id, Region.id.in_(ids)))
    return {rid: zid for rid, zid in rows.all()}


def region_in_zones(region_id: Optional[UUID], zone_by_region: Dict[UUID, UUID], allowed: Optional[List[UUID]]) -> bool:
    """allowed None = full access. A regionless record is outside every zone."""
    if allowed is None:
        return True
    return region_id is not None and zone_by_region.get(region_id) in allowed


async def load_stores(db: AsyncSession, org_id: UUID, store_ids: Iterable[UUID]) -> Dict[UUID, Store]:
    ids = set(store_ids)
    if not ids:
        return {}
    rows = await db.execute(select(Store).where(Store.org_id == org_id, Store.id.in_(ids)))
    return {s.id: s for s in rows.scalars().all()}


@dataclass
class Holder:
    type: str
    id: UUID
    name: str
    region_id: Optional[UUID]


async def load_holders(db: AsyncSession, org_id: UUID, pairs: Iterable[Tuple[str, UUID]]) -> Dict[Tuple[str, UUID], Holder]:
    emp_ids = {i for t, i in pairs if t == "employee"}
    site_ids = {i for t, i in pairs if t == "site"}
    out: Dict[Tuple[str, UUID], Holder] = {}
    if emp_ids:
        for e in (await db.execute(select(Employee).where(Employee.org_id == org_id, Employee.id.in_(emp_ids)))).scalars().all():
            out[("employee", e.id)] = Holder("employee", e.id, f"{e.first_name} {e.last_name}".strip(), e.region_id)
    if site_ids:
        for s in (await db.execute(select(Site).where(Site.org_id == org_id, Site.id.in_(site_ids)))).scalars().all():
            out[("site", s.id)] = Holder("site", s.id, s.site_name, s.region_id)
    return out


def make_event(org_id, unit_id, event_type, from_status, to_status, actor_id, *, holder_type=None, holder_id=None,
               store_id=None, notes=None, event_date=None, condition=None, cross_region=None) -> AssetUnitEvent:
    return AssetUnitEvent(
        org_id=org_id, unit_id=unit_id, event_type=event_type, from_status=from_status, to_status=to_status,
        holder_type=holder_type, holder_id=holder_id, store_id=store_id, actor_id=actor_id, notes=notes,
        event_date=event_date, condition=condition, cross_region=cross_region,
    )


async def lock_units(db: AsyncSession, org_id: UUID, *, codes: Sequence[str] = (), ids: Sequence[UUID] = ()) -> List[AssetUnit]:
    """Lock the matching rows in id order. By code only the LIVE unit of a code is matched (not written-off generations)."""
    conds = []
    if codes:
        conds.append((AssetUnit.unit_code.in_(list(codes))) & (AssetUnit.status != "written_off"))
    if ids:
        conds.append(AssetUnit.id.in_(list(ids)))
    if not conds:
        return []
    query = select(AssetUnit).where(AssetUnit.org_id == org_id, or_(*conds)).order_by(AssetUnit.id).with_for_update()
    return list((await db.execute(query)).scalars().all())


# ── Issue ─────────────────────────────────────────────────────────────────────

async def resolve_issue_holder(
    db: AsyncSession, org_id: UUID, role: str, allowed_zone_ids: Optional[List[UUID]], holder_type: str, holder_id: UUID,
) -> Holder:
    """Validate the recipient. Employees must be active/rehired (zone managers: in their zones); sites are admin/director/hr only."""
    if holder_type not in HOLDER_TYPES:
        raise HTTPException(status_code=400, detail="holder_type must be 'employee' or 'site'")
    if holder_type == "site" and role not in WRITE_ROLES:
        raise HTTPException(status_code=403, detail="Only admin, director or hr can issue units to a site")
    if holder_type == "employee":
        emp = (await db.execute(select(Employee).where(Employee.id == holder_id, Employee.org_id == org_id))).scalar_one_or_none()
        if not emp:
            raise HTTPException(status_code=404, detail="Employee not found")
        if emp.employment_status not in (EmploymentStatus.ACTIVE, EmploymentStatus.REHIRED):
            raise HTTPException(status_code=400, detail="Assets can only be issued to active or rehired employees")
        if role == "zone_manager":
            zones = await zone_ids_by_region(db, org_id, [emp.region_id])
            if not region_in_zones(emp.region_id, zones, allowed_zone_ids):
                raise HTTPException(status_code=403, detail="You can only issue assets to guards in your assigned zones")
        return Holder("employee", emp.id, f"{emp.first_name} {emp.last_name}".strip(), emp.region_id)
    site = (await db.execute(select(Site).where(Site.id == holder_id, Site.org_id == org_id))).scalar_one_or_none()
    if not site:
        raise HTTPException(status_code=404, detail="Site not found")
    return Holder("site", site.id, site.site_name, site.region_id)


async def issue_units(
    db: AsyncSession, *, org_id: UUID, actor_id: UUID, role: str, allowed_zone_ids: Optional[List[UUID]],
    holder_type: str, holder_id: UUID, codes: List[str], issue_date: date,
    issue_condition: Optional[str] = None, notes: Optional[str] = None,
) -> Tuple[List[AssetUnit], List[str], Holder]:
    """All-or-nothing issue by code. Returns (units in request order, cross-region codes, holder). Caller commits."""
    require_issue_role(role)
    codes = clean_codes(codes)
    ensure_date_not_future(issue_date, "Issue date")
    if issue_condition is not None and issue_condition not in UNIT_CONDITIONS:
        raise HTTPException(status_code=400, detail=f"issue_condition must be one of: {', '.join(UNIT_CONDITIONS)}")
    holder = await resolve_issue_holder(db, org_id, role, allowed_zone_ids, holder_type, holder_id)

    locked = await lock_units(db, org_id, codes=codes)
    stores = await load_stores(db, org_id, {u.store_id for u in locked})
    zones = await zone_ids_by_region(db, org_id, [s.region_id for s in stores.values()])
    # A zone manager only sees units stored in their zones; anything else looks like "not found".
    visible = {u.unit_code: u for u in locked if region_in_zones(stores[u.store_id].region_id, zones, allowed_zone_ids)}
    ensure_issuable(visible, codes)

    units, cross = [], []
    for code in codes:
        unit = visible[code]
        is_cross = compute_cross_region(stores[unit.store_id].region_id, holder.region_id)
        previous = unit.status
        unit.status = "issued"
        unit.holder_type, unit.holder_id = holder.type, holder.id
        unit.issue_date = issue_date
        if issue_condition:
            unit.condition = issue_condition
        db.add(make_event(
            org_id, unit.id, "issued", previous, "issued", actor_id, holder_type=holder.type, holder_id=holder.id,
            store_id=unit.store_id, notes=notes, event_date=issue_date, cross_region=is_cross, condition=issue_condition,
        ))
        units.append(unit)
        if is_cross:
            cross.append(code)
    return units, cross, holder


# ── Return / recovery ─────────────────────────────────────────────────────────

@dataclass
class ReturnEntry:
    condition: str
    unit_id: Optional[UUID] = None
    unit_code: Optional[str] = None
    notes: Optional[str] = None


async def return_units(
    db: AsyncSession, *, org_id: UUID, actor_id: UUID, role: str, allowed_zone_ids: Optional[List[UUID]],
    entries: List[ReturnEntry], return_date: date, receiving_store_id: Optional[UUID] = None,
    expected_holder: Optional[Tuple[str, UUID]] = None,
) -> List[AssetUnit]:
    """Return issued units (or recover lost/absconded ones, admin/director/hr only). All or nothing. Caller commits.

    good|fair -> in_store, poor|damaged -> damaged, lost -> lost (see utils.asset_units.RETURN_MAP). The receiving store
    defaults to the holder's region store, falling back to the unit's current store; a lost unit keeps its store.
    expected_holder restricts the call to units held by that employee/site (bulk-return and offboard).
    """
    require_issue_role(role)
    if not entries:
        return []
    ids = [e.unit_id for e in entries if e.unit_id]
    codes = [e.unit_code.strip().upper() for e in entries if e.unit_code and e.unit_code.strip()]
    if any(bool(e.unit_id) == bool(e.unit_code and e.unit_code.strip()) for e in entries):
        raise HTTPException(status_code=400, detail="Each return needs exactly one of unit_id or unit_code")
    if len(set(ids)) != len(ids) or len(set(codes)) != len(codes):
        raise HTTPException(status_code=400, detail="The same unit is listed more than once")

    locked = await lock_units(db, org_id, codes=codes, ids=ids)
    by_id = {u.id: u for u in locked}
    by_code = {u.unit_code: u for u in locked if u.status != "written_off"}
    resolved: List[Tuple[AssetUnit, ReturnEntry]] = []
    missing = []
    for e in entries:
        unit = by_id.get(e.unit_id) if e.unit_id else by_code.get(e.unit_code.strip().upper())
        if unit is None:
            missing.append(str(e.unit_id) if e.unit_id else e.unit_code)
        else:
            resolved.append((unit, e))
    if missing:
        raise HTTPException(status_code=404, detail=f"Unit not found: {', '.join(missing)}")
    if len({u.id for u, _ in resolved}) != len(resolved):
        raise HTTPException(status_code=400, detail="The same unit is listed more than once")

    # ── validate everything first ────────────────────────────────────────────
    plans = []
    for unit, e in resolved:
        recovery = unit.status in ("lost", "absconded")
        if unit.status != "issued" and not recovery:
            raise HTTPException(status_code=409, detail=f"{unit.unit_code} cannot be returned, it is {unit.status}")
        if recovery:
            require_abscond_role(role)  # recovering a lost/absconded unit: admin/director/hr only
        new_status, new_condition, event_type = map_return_condition(e.condition, recovery=recovery)
        if expected_holder is not None and (unit.holder_type, unit.holder_id) != expected_holder:
            raise HTTPException(status_code=404, detail=f"{unit.unit_code} is not held by this {expected_holder[0]}")
        ensure_return_date_valid(return_date, unit.issue_date, unit.unit_code)
        plans.append((unit, e, new_status, new_condition, event_type))

    holders = await load_holders(db, org_id, {(u.holder_type, u.holder_id) for u, *_ in plans if u.holder_id})
    explicit = None
    if receiving_store_id is not None:
        explicit = (await load_stores(db, org_id, [receiving_store_id])).get(receiving_store_id)
        if explicit is None:
            raise HTTPException(status_code=404, detail="Receiving store not found")
        if explicit.status != "active":
            raise HTTPException(status_code=409, detail="That store is inactive")

    holder_regions = {h.region_id for h in holders.values() if h.region_id}
    region_stores: Dict[UUID, Store] = {}
    if holder_regions:
        rows = await db.execute(select(Store).where(
            Store.org_id == org_id, Store.region_id.in_(holder_regions), Store.status == "active"))
        region_stores = {s.region_id: s for s in rows.scalars().all()}
    unit_stores = await load_stores(db, org_id, {u.store_id for u, *_ in plans})
    zones = await zone_ids_by_region(db, org_id, (
        [h.region_id for h in holders.values()] + [s.region_id for s in unit_stores.values()]
        + [s.region_id for s in region_stores.values()] + ([explicit.region_id] if explicit else [])
    ))

    resolved_targets = []
    for unit, e, new_status, new_condition, event_type in plans:
        holder = holders.get((unit.holder_type, unit.holder_id)) if unit.holder_id else None
        if role == "zone_manager":
            # zone managers return units of guards in their zones only (never site-held units; recovery is blocked above)
            if holder is None or holder.type != "employee" or not region_in_zones(holder.region_id, zones, allowed_zone_ids):
                raise HTTPException(status_code=403, detail="You can only return units held by guards in your assigned zones")
        if new_status == "lost":
            target = unit_stores[unit.store_id]        # a lost unit has no receiving store; it stays where it was issued from
        elif explicit is not None:
            target = explicit
        elif holder is not None and holder.region_id in region_stores:
            target = region_stores[holder.region_id]
        else:
            target = unit_stores[unit.store_id]
        if new_status != "lost" and role == "zone_manager" and not region_in_zones(target.region_id, zones, allowed_zone_ids):
            raise HTTPException(status_code=403, detail="Choose a receiving store in your assigned zones")
        resolved_targets.append((unit, e, new_status, new_condition, event_type, target, holder))

    # ── apply ────────────────────────────────────────────────────────────────
    for unit, e, new_status, new_condition, event_type, target, holder in resolved_targets:
        previous = unit.status
        h_type, h_id = unit.holder_type, unit.holder_id      # snapshot for the event before clearing
        unit.status = new_status
        if new_condition:
            unit.condition = new_condition
        if new_status != "lost":
            unit.store_id = target.id
        unit.holder_type, unit.holder_id = None, None
        if new_status in ("in_store", "damaged"):
            unit.issue_date = None
        db.add(make_event(
            org_id, unit.id, event_type, previous, new_status, actor_id, holder_type=h_type, holder_id=h_id,
            store_id=unit.store_id, notes=e.notes, event_date=return_date, condition=e.condition,
        ))
    return [u for u, *_ in resolved_targets]


# ── Absconded ─────────────────────────────────────────────────────────────────

async def abscond_units(
    db: AsyncSession, *, org_id: UUID, actor_id: UUID, role: str, abscond_date: date,
    codes: Sequence[str] = (), ids: Sequence[UUID] = (), notes: Optional[Dict[UUID, Optional[str]]] = None,
    default_note: Optional[str] = None, expected_holder: Optional[Tuple[str, UUID]] = None,
) -> List[AssetUnit]:
    """Mark issued units absconded: status absconded, holder and issue_date kept for the record. Admin/director/hr only."""
    require_abscond_role(role)
    codes = [c.strip().upper() for c in codes if c and c.strip()]
    ids = list(ids)
    if not codes and not ids:
        return []
    locked = await lock_units(db, org_id, codes=codes, ids=ids)
    found_ids = {u.id for u in locked}
    found_codes = {u.unit_code for u in locked}
    missing = [str(i) for i in ids if i not in found_ids] + [c for c in codes if c not in found_codes]
    if missing:
        raise HTTPException(status_code=404, detail=f"Unit not found: {', '.join(missing)}")
    for unit in locked:
        if unit.status != "issued":
            raise HTTPException(status_code=409, detail=f"{unit.unit_code} cannot be marked absconded, it is {unit.status}")
        if expected_holder is not None and (unit.holder_type, unit.holder_id) != expected_holder:
            raise HTTPException(status_code=404, detail=f"{unit.unit_code} is not held by this {expected_holder[0]}")
        ensure_return_date_valid(abscond_date, unit.issue_date, unit.unit_code)
    for unit in locked:
        unit.status = "absconded"
        note = (notes or {}).get(unit.id) or default_note
        db.add(make_event(
            org_id, unit.id, "absconded", "issued", "absconded", actor_id, holder_type=unit.holder_type,
            holder_id=unit.holder_id, store_id=unit.store_id, notes=note, event_date=abscond_date,
        ))
    return locked


# ── Reads shared by inventory / employees ─────────────────────────────────────

async def unit_stats_for_items(db: AsyncSession, org_id: UUID, item_ids: Iterable[UUID]) -> Dict[UUID, Dict[str, object]]:
    """Derived count fields for individually tracked items: one GROUP BY for all of them."""
    ids = set(item_ids)
    if not ids:
        return {}
    value = func.coalesce(AssetUnit.unit_cost, InventoryItem.unit_cost, 0)
    rows = (await db.execute(
        select(AssetUnit.item_id, AssetUnit.status, func.count(AssetUnit.id), func.coalesce(func.sum(value), 0))
        .join(InventoryItem, InventoryItem.id == AssetUnit.item_id)
        .where(AssetUnit.org_id == org_id, InventoryItem.org_id == org_id, AssetUnit.item_id.in_(ids))
        .group_by(AssetUnit.item_id, AssetUnit.status)
    )).all()
    counts: Dict[UUID, Dict[str, int]] = {i: {} for i in ids}
    owned_value: Dict[UUID, float] = {i: 0.0 for i in ids}
    for item_id, status, n, total in rows:
        counts[item_id][status] = n
        if status in OWNED_STATUSES:
            owned_value[item_id] += float(total or 0)
    return {i: derive_item_numbers(counts[i], owned_value[i]) for i in ids}


async def held_unit_item_ids(
    db: AsyncSession, org_id: UUID, employee_ids: Iterable[UUID], item_ids: Optional[Iterable[UUID]] = None,
) -> Dict[UUID, Set[UUID]]:
    """employee id -> item ids of units they currently hold. Only status 'issued' counts: lost and absconded
    units are not held, so they never count toward the guard kit or profile completion."""
    ids = list(employee_ids)
    if not ids:
        return {}
    query = select(AssetUnit.holder_id, AssetUnit.item_id).where(
        AssetUnit.org_id == org_id, AssetUnit.holder_type == "employee", AssetUnit.holder_id.in_(ids),
        AssetUnit.status == "issued",
    )
    if item_ids is not None:
        query = query.where(AssetUnit.item_id.in_(list(item_ids)))
    out: Dict[UUID, Set[UUID]] = {}
    for holder_id, item_id in (await db.execute(query.distinct())).all():
        out.setdefault(holder_id, set()).add(item_id)
    return out
