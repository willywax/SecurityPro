# Asset units router - individually tracked units (Phase 1: register, replace, write-off, read).
# Static paths (/register, /summary) are declared before /{unit_id}.

from fastapi import APIRouter, HTTPException, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import IntegrityError
from sqlalchemy import and_, select, func, or_
from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from db.dependencies import get_db
from middleware.store_scope import store_scope_condition, require_store_in_scope
from middleware.zone_scope import get_zone_ids_for_user
from models.auth import User
from models.inventory import InventoryItem, Store, AssetUnit, AssetUnitEvent
from models.zone import Region
from models.employee import Employee
from models.site import Site
from utils.asset_unit_ops import (
    ReturnEntry, abscond_units, issue_units, load_holders, load_stores, region_in_zones, return_units, zone_ids_by_region,
)
from utils.asset_units import (
    MAX_ISSUE_QUANTITY, MAX_REGISTER_QUANTITY, TRACKING_INDIVIDUAL, UNIT_CONDITIONS,
    allocate_serial_block, clean_codes, ensure_replacement_allowed, ensure_write_off_allowed,
    format_unit_code, normalize_code, require_abscond_role, require_issue_role, require_read_role, require_write_role,
)
from utils.auth import get_token_data

router = APIRouter(prefix="/asset-units", tags=["Asset Units"])

LABEL_LIMIT = MAX_REGISTER_QUANTITY     # one register batch always fits on a label sheet run; more is "narrow the selection"


# ── Schemas ───────────────────────────────────────────────────────────────────

class RegisterUnits(BaseModel):
    item_id: UUID
    store_id: UUID
    quantity: int = Field(ge=1, le=MAX_REGISTER_QUANTITY)
    series_region_code: Optional[str] = None      # required only when the store has no region
    condition: str = "good"
    size: Optional[str] = None
    unit_cost: Optional[float] = Field(default=None, ge=0)
    purchase_date: Optional[date] = None
    manufacturer_serials: Optional[List[str]] = None   # one per unit, in order
    notes: Optional[str] = None


class ReplaceUnit(BaseModel):
    store_id: Optional[UUID] = None               # defaults to the old unit's store
    condition: str = "good"
    size: Optional[str] = None
    manufacturer_serial: Optional[str] = None
    unit_cost: Optional[float] = Field(default=None, ge=0)
    purchase_date: Optional[date] = None
    notes: Optional[str] = None


class WriteOffUnit(BaseModel):
    reason: str


class IssueUnits(BaseModel):
    holder_type: str                                # employee|site
    holder_id: UUID
    unit_codes: List[str] = Field(min_length=1, max_length=MAX_ISSUE_QUANTITY)
    issue_date: date                                # the client's local date; never defaulted by the server
    issue_condition: Optional[str] = None           # good|fair|poor; unchanged when omitted
    notes: Optional[str] = None


class ReturnUnitItem(BaseModel):
    unit_id: Optional[UUID] = None
    unit_code: Optional[str] = None
    condition: str                                  # good|fair|poor|damaged|lost
    notes: Optional[str] = None


class ReturnUnits(BaseModel):
    returns: List[ReturnUnitItem] = Field(min_length=1, max_length=MAX_ISSUE_QUANTITY)
    return_date: date
    receiving_store_id: Optional[UUID] = None       # default: the holder's region store


class AbscondUnits(BaseModel):
    unit_codes: List[str] = Field(min_length=1, max_length=MAX_ISSUE_QUANTITY)
    absconded_date: date
    notes: Optional[str] = None


class LookupUnits(BaseModel):
    unit_codes: List[str] = Field(min_length=1, max_length=MAX_ISSUE_QUANTITY)


class LookupRow(BaseModel):
    unit_code: str
    found: bool
    issuable: bool = False
    unit_id: Optional[UUID] = None
    status: Optional[str] = None
    item_name: Optional[str] = None
    size: Optional[str] = None
    store_id: Optional[UUID] = None
    store_name: Optional[str] = None


class UnitEventOut(BaseModel):
    id: UUID
    event_type: str
    event_date: Optional[date] = None
    condition: Optional[str] = None
    cross_region: Optional[bool] = None
    from_status: Optional[str] = None
    to_status: Optional[str] = None
    holder_type: Optional[str] = None
    holder_id: Optional[UUID] = None
    holder_name: Optional[str] = None
    store_id: Optional[UUID] = None
    store_name: Optional[str] = None
    actor_id: Optional[UUID] = None
    actor_name: Optional[str] = None
    notes: Optional[str] = None
    created_at: datetime


class GenerationLink(BaseModel):
    """Another physical unit that carried the same code (a replacement chain link)."""
    id: UUID
    generation: int
    status: str
    created_at: datetime


class UnitOut(BaseModel):
    id: UUID
    org_id: UUID
    item_id: UUID
    item_name: Optional[str] = None
    short_code: Optional[str] = None
    store_id: UUID
    store_name: Optional[str] = None
    series_region_code: str
    unit_code: str
    serial_no: int
    status: str
    condition: str
    holder_type: Optional[str] = None
    holder_id: Optional[UUID] = None
    holder_name: Optional[str] = None
    issue_date: Optional[date] = None
    size: Optional[str] = None
    manufacturer_serial: Optional[str] = None
    purchase_date: Optional[date] = None
    unit_cost: Optional[float] = None
    replaces_unit_id: Optional[UUID] = None
    generation: int
    created_at: datetime
    events: List[UnitEventOut] = []
    replaces_chain: List[GenerationLink] = []       # earlier generations of this code, oldest first (detail only)
    replaced_by: Optional[GenerationLink] = None    # the next generation, if this unit was replaced (detail only)


class LabelRow(BaseModel):
    unit_id: UUID
    unit_code: str
    item_id: UUID
    item_name: str
    short_code: Optional[str] = None
    size: Optional[str] = None
    status: str
    store_name: Optional[str] = None


class LabelsResponse(BaseModel):
    labels: List[LabelRow]
    total: int                                      # every matching unit, even beyond the cap
    limit: int
    truncated: bool                                 # total > limit: the list is cut, narrow the selection


class RegisterResult(BaseModel):
    units: List[UnitOut]
    codes: List[str]


class IssueResult(BaseModel):
    units: List[UnitOut]
    codes: List[str]
    cross_region_codes: List[str] = []              # issued from a store in another region than the holder's


class UnitsResult(BaseModel):
    units: List[UnitOut]
    codes: List[str]


class UnitListResponse(BaseModel):
    asset_units: List[UnitOut]
    total: int
    page: int
    page_size: int
    total_pages: int


class SummaryRow(BaseModel):
    store_id: UUID
    store_name: str
    region_code: Optional[str] = None
    status: str
    count: int


class SummaryResponse(BaseModel):
    rows: List[SummaryRow]
    totals_by_status: dict
    total: int


# ── Helpers ───────────────────────────────────────────────────────────────────

async def _build(db: AsyncSession, org_id: UUID, units: List[AssetUnit]) -> List[UnitOut]:
    """Batched enrichment with item and store names."""
    if not units:
        return []
    items = {i.id: i for i in (await db.execute(
        select(InventoryItem).where(InventoryItem.org_id == org_id, InventoryItem.id.in_({u.item_id for u in units}))
    )).scalars().all()}
    stores = {s.id: s for s in (await db.execute(
        select(Store).where(Store.org_id == org_id, Store.id.in_({u.store_id for u in units}))
    )).scalars().all()}
    emp_ids = {u.holder_id for u in units if u.holder_type == "employee" and u.holder_id}
    site_ids = {u.holder_id for u in units if u.holder_type == "site" and u.holder_id}
    holder_names = {}
    if emp_ids:
        for e in (await db.execute(select(Employee).where(Employee.org_id == org_id, Employee.id.in_(emp_ids)))).scalars().all():
            holder_names[("employee", e.id)] = f"{e.first_name} {e.last_name}".strip()
    if site_ids:
        for st in (await db.execute(select(Site).where(Site.org_id == org_id, Site.id.in_(site_ids)))).scalars().all():
            holder_names[("site", st.id)] = st.site_name
    return [
        UnitOut(
            holder_name=holder_names.get((u.holder_type, u.holder_id)), issue_date=u.issue_date,
            id=u.id, org_id=u.org_id, item_id=u.item_id,
            item_name=items[u.item_id].item_name if u.item_id in items else None,
            short_code=items[u.item_id].short_code if u.item_id in items else None,
            store_id=u.store_id, store_name=stores[u.store_id].store_name if u.store_id in stores else None,
            series_region_code=u.series_region_code, unit_code=u.unit_code, serial_no=u.serial_no,
            status=u.status, condition=u.condition, holder_type=u.holder_type, holder_id=u.holder_id,
            size=u.size, manufacturer_serial=u.manufacturer_serial, purchase_date=u.purchase_date,
            unit_cost=float(u.unit_cost) if u.unit_cost is not None else None,
            replaces_unit_id=u.replaces_unit_id, generation=u.generation, created_at=u.created_at,
        )
        for u in units
    ]


async def _events_for(db: AsyncSession, org_id: UUID, unit_id: UUID) -> List[UnitEventOut]:
    events = (await db.execute(
        select(AssetUnitEvent).where(AssetUnitEvent.org_id == org_id, AssetUnitEvent.unit_id == unit_id)
        .order_by(AssetUnitEvent.created_at, AssetUnitEvent.id)
    )).scalars().all()
    actor_ids = {e.actor_id for e in events if e.actor_id}
    names = {}
    if actor_ids:
        rows = await db.execute(select(User).where(User.org_id == org_id, User.id.in_(actor_ids)))
        names = {u.id: f"{u.first_name} {u.last_name}".strip() for u in rows.scalars().all()}
    holders = await load_holders(db, org_id, {(e.holder_type, e.holder_id) for e in events if e.holder_type and e.holder_id})
    stores = await load_stores(db, org_id, {e.store_id for e in events if e.store_id})
    return [
        UnitEventOut(
            id=e.id, event_type=e.event_type, from_status=e.from_status, to_status=e.to_status,
            holder_type=e.holder_type, holder_id=e.holder_id, store_id=e.store_id, actor_id=e.actor_id,
            holder_name=holders[(e.holder_type, e.holder_id)].name if (e.holder_type, e.holder_id) in holders else None,
            store_name=stores[e.store_id].store_name if e.store_id in stores else None,
            actor_name=names.get(e.actor_id), notes=e.notes, created_at=e.created_at,
            event_date=e.event_date, condition=e.condition, cross_region=e.cross_region,
        )
        for e in events
    ]


async def _generation_links(db: AsyncSession, org_id: UUID, unit: AssetUnit, allowed: Optional[List[UUID]]):
    """Other generations of the same code (a replacement reuses the exact code), limited to stores the caller may see."""
    others = (await db.execute(
        select(AssetUnit).where(AssetUnit.org_id == org_id, AssetUnit.unit_code == unit.unit_code, AssetUnit.id != unit.id)
        .order_by(AssetUnit.generation)
    )).scalars().all()
    stores = await load_stores(db, org_id, {o.store_id for o in others})
    zones = await zone_ids_by_region(db, org_id, [s.region_id for s in stores.values()])
    visible = [o for o in others if region_in_zones(stores[o.store_id].region_id, zones, allowed)]
    link = lambda o: GenerationLink(id=o.id, generation=o.generation, status=o.status, created_at=o.created_at)  # noqa: E731
    earlier = [link(o) for o in visible if o.generation < unit.generation]
    later = next((link(o) for o in visible if o.generation == unit.generation + 1), None)
    return earlier, later


async def _detail(db: AsyncSession, org_id: UUID, unit: AssetUnit, allowed: Optional[List[UUID]]) -> UnitOut:
    """One unit with names, the full event timeline and the replacement chain."""
    out = (await _build(db, org_id, [unit]))[0]
    out.events = await _events_for(db, org_id, unit.id)
    out.replaces_chain, out.replaced_by = await _generation_links(db, org_id, unit, allowed)
    return out


async def _active_store(db: AsyncSession, org_id: UUID, store_id: UUID) -> Store:
    store = (await db.execute(
        select(Store).where(Store.id == store_id, Store.org_id == org_id)
    )).scalar_one_or_none()
    if not store:
        raise HTTPException(status_code=404, detail="Store not found")
    if store.status != "active":
        raise HTTPException(status_code=409, detail="That store is inactive")
    return store


async def _unit_in_scope(db: AsyncSession, org_id: UUID, user_id: UUID, role: str, unit_id: UUID, lock: bool = False) -> AssetUnit:
    """Fetch-or-404 with org filter, then zone-scope check on the unit's store (403)."""
    query = select(AssetUnit).where(AssetUnit.id == unit_id, AssetUnit.org_id == org_id)
    if lock:
        query = query.with_for_update()
    unit = (await db.execute(query)).scalar_one_or_none()
    if not unit:
        raise HTTPException(status_code=404, detail="Asset unit not found")
    allowed = await get_zone_ids_for_user(user_id, role, org_id, db)
    store = (await db.execute(select(Store).where(Store.id == unit.store_id, Store.org_id == org_id))).scalar_one()
    await require_store_in_scope(db, org_id, store, allowed)
    return unit


def _event(org_id, unit, event_type, from_status, to_status, actor_id, notes, store_id=None) -> AssetUnitEvent:
    return AssetUnitEvent(
        org_id=org_id, unit_id=unit.id, event_type=event_type, from_status=from_status, to_status=to_status,
        holder_type=unit.holder_type, holder_id=unit.holder_id,
        store_id=store_id if store_id is not None else unit.store_id, actor_id=actor_id, notes=notes,
    )


def _check_condition(condition: str) -> None:
    if condition not in UNIT_CONDITIONS:
        raise HTTPException(status_code=400, detail=f"condition must be one of: {', '.join(UNIT_CONDITIONS)}")


def _money(value: Optional[float]) -> Optional[Decimal]:
    return Decimal(str(value)) if value is not None else None


# ── Register ──────────────────────────────────────────────────────────────────

@router.post("/register", response_model=RegisterResult, status_code=status.HTTP_201_CREATED)
async def register_units(
    data: RegisterUnits,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    """Receive N units of an individually tracked item: N units + their codes in one transaction."""
    org_id = UUID(token_data["org_id"])
    user_id = UUID(token_data["sub"])
    require_write_role(token_data.get("role", ""))

    item = (await db.execute(
        select(InventoryItem).where(InventoryItem.id == data.item_id, InventoryItem.org_id == org_id)
    )).scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail="Inventory item not found")
    if item.tracking_mode != TRACKING_INDIVIDUAL or not item.short_code:
        raise HTTPException(status_code=409, detail="This item is not tracked individually")
    if item.status != "active":
        raise HTTPException(status_code=409, detail="This item is inactive")

    store = await _active_store(db, org_id, data.store_id)
    _check_condition(data.condition)

    serials = None
    if data.manufacturer_serials is not None:
        serials = [(s or "").strip() or None for s in data.manufacturer_serials]
        if len(serials) != data.quantity:
            raise HTTPException(status_code=400, detail="Provide one manufacturer serial per unit, or none")

    # Series region = the receiving store's region; a regionless store needs it chosen here.
    requested = normalize_code(data.series_region_code, "Series region code")
    if store.region_id is not None:
        region = (await db.execute(
            select(Region).where(Region.id == store.region_id, Region.org_id == org_id)
        )).scalar_one()
        if not region.region_code:
            raise HTTPException(status_code=409, detail=f"Region {region.region_name} has no region code yet; set one first")
        if requested is not None and requested != region.region_code:
            raise HTTPException(status_code=400, detail="Series region must match the receiving store's region")
        series = region.region_code
    else:
        if requested is None:
            raise HTTPException(status_code=400, detail="This store has no region; choose the series region code")
        exists = (await db.execute(
            select(Region.id).where(Region.org_id == org_id, Region.region_code == requested)
        )).first()
        if not exists:
            raise HTTPException(status_code=400, detail=f"No region has the code {requested}")
        series = requested

    first = await allocate_serial_block(db, org_id, item.id, series, data.quantity)
    units = []
    for i in range(data.quantity):
        serial = first + i
        units.append(AssetUnit(
            org_id=org_id, created_by=user_id, item_id=item.id, store_id=store.id,
            series_region_code=series, serial_no=serial,
            unit_code=format_unit_code(item.short_code, series, serial),
            status="in_store", condition=data.condition, size=data.size,
            manufacturer_serial=serials[i] if serials else None,
            purchase_date=data.purchase_date, unit_cost=_money(data.unit_cost), generation=1,
        ))
    db.add_all(units)
    await db.flush()
    db.add_all([_event(org_id, u, "registered", None, "in_store", user_id, data.notes) for u in units])
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Unit code collision; please retry")
    for u in units:
        await db.refresh(u)
    built = await _build(db, org_id, units)
    return RegisterResult(units=built, codes=[u.unit_code for u in units])


# ── Issue / return / abscond (Phase 2) ────────────────────────────────────────

@router.post("/issue", response_model=IssueResult, status_code=status.HTTP_201_CREATED)
async def issue_units_endpoint(
    data: IssueUnits,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    """Issue units by code to an employee or site, all or nothing. 409 names units that are not in store;
    two concurrent requests for the same unit: exactly one wins (row lock). Zone managers: guards and stores in their zones."""
    org_id = UUID(token_data["org_id"])
    user_id = UUID(token_data["sub"])
    role = token_data.get("role", "")
    require_issue_role(role)
    allowed = await get_zone_ids_for_user(user_id, role, org_id, db)
    units, cross, _ = await issue_units(
        db, org_id=org_id, actor_id=user_id, role=role, allowed_zone_ids=allowed, holder_type=data.holder_type,
        holder_id=data.holder_id, codes=data.unit_codes, issue_date=data.issue_date,
        issue_condition=data.issue_condition, notes=data.notes,
    )
    await db.commit()
    for u in units:
        await db.refresh(u)
    return IssueResult(units=await _build(db, org_id, units), codes=[u.unit_code for u in units], cross_region_codes=cross)


@router.post("/return", response_model=UnitsResult)
async def return_units_endpoint(
    data: ReturnUnits,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    """Return issued units: good|fair -> in_store, poor|damaged -> damaged, lost -> lost. Lost and absconded units can
    also be recovered here (admin/director/hr only, event 'recovered'). All or nothing."""
    org_id = UUID(token_data["org_id"])
    user_id = UUID(token_data["sub"])
    role = token_data.get("role", "")
    require_issue_role(role)
    allowed = await get_zone_ids_for_user(user_id, role, org_id, db)
    units = await return_units(
        db, org_id=org_id, actor_id=user_id, role=role, allowed_zone_ids=allowed,
        entries=[ReturnEntry(condition=r.condition, unit_id=r.unit_id, unit_code=r.unit_code, notes=r.notes) for r in data.returns],
        return_date=data.return_date, receiving_store_id=data.receiving_store_id,
    )
    await db.commit()
    for u in units:
        await db.refresh(u)
    return UnitsResult(units=await _build(db, org_id, units), codes=[u.unit_code for u in units])


@router.post("/abscond", response_model=UnitsResult)
async def abscond_units_endpoint(
    data: AbscondUnits,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    """Mark issued units absconded (holder kept for the record). admin/director/hr only; checked before any write."""
    org_id = UUID(token_data["org_id"])
    user_id = UUID(token_data["sub"])
    role = token_data.get("role", "")
    require_abscond_role(role)
    codes = clean_codes(data.unit_codes)
    units = await abscond_units(db, org_id=org_id, actor_id=user_id, role=role, abscond_date=data.absconded_date,
                                codes=codes, default_note=data.notes)
    await db.commit()
    for u in units:
        await db.refresh(u)
    return UnitsResult(units=await _build(db, org_id, units), codes=[u.unit_code for u in units])


@router.post("/lookup", response_model=List[LookupRow])
async def lookup_units(
    data: LookupUnits,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    """Preview typed/pasted/expanded codes before issuing: which exist, their status, and which can be issued.
    Zone managers only see units stored in their zones (others look like 'not found'). Read-only, no locks."""
    org_id = UUID(token_data["org_id"])
    role = token_data.get("role", "")
    require_issue_role(role)
    allowed = await get_zone_ids_for_user(UUID(token_data["sub"]), role, org_id, db)
    codes = clean_codes(data.unit_codes)
    units = (await db.execute(
        select(AssetUnit).where(AssetUnit.org_id == org_id, AssetUnit.unit_code.in_(codes), AssetUnit.status != "written_off")
    )).scalars().all()
    stores = await load_stores(db, org_id, {u.store_id for u in units})
    zones = await zone_ids_by_region(db, org_id, [s.region_id for s in stores.values()])
    item_ids = {u.item_id for u in units}
    items = {}
    if item_ids:
        items = {i.id: i.item_name for i in (await db.execute(
            select(InventoryItem).where(InventoryItem.org_id == org_id, InventoryItem.id.in_(item_ids))
        )).scalars().all()}
    visible = {u.unit_code: u for u in units if region_in_zones(stores[u.store_id].region_id, zones, allowed)}
    rows = []
    for code in codes:
        u = visible.get(code)
        if u is None:
            rows.append(LookupRow(unit_code=code, found=False))
        else:
            rows.append(LookupRow(
                unit_code=code, found=True, issuable=u.status == "in_store", unit_id=u.id, status=u.status,
                item_name=items.get(u.item_id), size=u.size, store_id=u.store_id, store_name=stores[u.store_id].store_name,
            ))
    return rows


# ── Summary / list ────────────────────────────────────────────────────────────

@router.get("/summary", response_model=SummaryResponse)
async def units_summary(
    item_id: Optional[UUID] = Query(None),
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    """Unit counts grouped by store and status, scoped like the other endpoints."""
    org_id = UUID(token_data["org_id"])
    role = token_data.get("role", "")
    require_read_role(role)
    allowed = await get_zone_ids_for_user(UUID(token_data["sub"]), role, org_id, db)

    query = (
        select(Store.id, Store.store_name, Region.region_code, AssetUnit.status, func.count(AssetUnit.id))
        .select_from(AssetUnit)
        .join(Store, Store.id == AssetUnit.store_id)
        .outerjoin(Region, Region.id == Store.region_id)
        .where(AssetUnit.org_id == org_id, Store.org_id == org_id)
    )
    if item_id:
        query = query.where(AssetUnit.item_id == item_id)
    cond = store_scope_condition(org_id, allowed)
    if cond is not None:
        query = query.where(cond)
    rows = (await db.execute(
        query.group_by(Store.id, Store.store_name, Region.region_code, AssetUnit.status)
        .order_by(Store.store_name, AssetUnit.status)
    )).all()

    totals: dict = {}
    for _, _, _, st, n in rows:
        totals[st] = totals.get(st, 0) + n
    return SummaryResponse(
        rows=[SummaryRow(store_id=r[0], store_name=r[1], region_code=r[2], status=r[3], count=r[4]) for r in rows],
        totals_by_status=totals,
        total=sum(totals.values()),
    )


@router.get("", response_model=UnitListResponse)
async def list_units(
    item_id: Optional[UUID] = Query(None),
    store_id: Optional[UUID] = Query(None),
    status_filter: Optional[str] = Query(None),
    holder_type: Optional[str] = Query(None),
    holder_id: Optional[UUID] = Query(None),
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    org_id = UUID(token_data["org_id"])
    role = token_data.get("role", "")
    require_read_role(role)
    allowed = await get_zone_ids_for_user(UUID(token_data["sub"]), role, org_id, db)

    query = (
        select(AssetUnit).join(Store, Store.id == AssetUnit.store_id)
        .where(AssetUnit.org_id == org_id, Store.org_id == org_id)
    )
    cond = store_scope_condition(org_id, allowed)
    if cond is not None:
        query = query.where(cond)
    if item_id:
        query = query.where(AssetUnit.item_id == item_id)
    if store_id:
        query = query.where(AssetUnit.store_id == store_id)
    if status_filter:
        query = query.where(AssetUnit.status == status_filter)
    if holder_type:
        query = query.where(AssetUnit.holder_type == holder_type)
    if holder_id:
        query = query.where(AssetUnit.holder_id == holder_id)
    if search and search.strip():
        like = f"%{search.strip()}%"
        query = query.where(or_(AssetUnit.unit_code.ilike(like), AssetUnit.manufacturer_serial.ilike(like)))

    total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar_one() or 0
    units = (await db.execute(
        query.order_by(AssetUnit.unit_code, AssetUnit.generation.desc())
        .offset((page - 1) * page_size).limit(page_size)
    )).scalars().all()
    return UnitListResponse(
        asset_units=await _build(db, org_id, units), total=total, page=page, page_size=page_size,
        total_pages=max(1, -(-total // page_size)),
    )


@router.get("/labels", response_model=LabelsResponse)
async def label_units(
    item_id: Optional[UUID] = Query(None),
    store_id: Optional[UUID] = Query(None),
    status_filter: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    series_region_code: Optional[str] = Query(None),
    serial_from: Optional[int] = Query(None, ge=1),
    serial_to: Optional[int] = Query(None, ge=1),
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    """Lean rows for label printing: a filtered selection or a code range (item + series + serial_from..serial_to).
    Written-off units are left out unless status_filter=written_off. Capped at LABEL_LIMIT rows: `truncated` tells the
    client to warn "narrow the selection". Read-only; reprinting writes no history. Same scope as the unit list."""
    org_id = UUID(token_data["org_id"])
    role = token_data.get("role", "")
    require_read_role(role)
    allowed = await get_zone_ids_for_user(UUID(token_data["sub"]), role, org_id, db)
    series = normalize_code(series_region_code, "Series region code")
    if serial_from is not None and serial_to is not None and serial_from > serial_to:
        raise HTTPException(status_code=400, detail="serial_from must not be greater than serial_to")

    query = (
        select(AssetUnit, InventoryItem.item_name, InventoryItem.short_code, Store.store_name)
        .join(Store, and_(Store.id == AssetUnit.store_id, Store.org_id == org_id))
        .join(InventoryItem, and_(InventoryItem.id == AssetUnit.item_id, InventoryItem.org_id == org_id))
        .where(AssetUnit.org_id == org_id)
    )
    cond = store_scope_condition(org_id, allowed)
    if cond is not None:
        query = query.where(cond)
    if status_filter:
        query = query.where(AssetUnit.status == status_filter)
    else:
        query = query.where(AssetUnit.status != "written_off")
    if item_id:
        query = query.where(AssetUnit.item_id == item_id)
    if store_id:
        query = query.where(AssetUnit.store_id == store_id)
    if series:
        query = query.where(AssetUnit.series_region_code == series)
    if serial_from is not None:
        query = query.where(AssetUnit.serial_no >= serial_from)
    if serial_to is not None:
        query = query.where(AssetUnit.serial_no <= serial_to)
    if search and search.strip():
        like = f"%{search.strip()}%"
        query = query.where(or_(AssetUnit.unit_code.ilike(like), AssetUnit.manufacturer_serial.ilike(like)))

    total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar_one() or 0
    rows = (await db.execute(
        query.order_by(InventoryItem.short_code, AssetUnit.series_region_code, AssetUnit.serial_no, AssetUnit.generation)
        .limit(LABEL_LIMIT)
    )).all()
    return LabelsResponse(
        labels=[
            LabelRow(unit_id=u.id, unit_code=u.unit_code, item_id=u.item_id, item_name=name, short_code=short,
                     size=u.size, status=u.status, store_name=store_name)
            for u, name, short, store_name in rows
        ],
        total=total, limit=LABEL_LIMIT, truncated=total > LABEL_LIMIT,
    )


@router.get("/by-code/{unit_code}", response_model=UnitOut)
async def get_unit_by_code(
    unit_code: str,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    """Search by code: the newest generation of that code the caller may see. A unit outside a zone manager's
    zones answers 404 (like lookup), so the search box does not reveal that it exists."""
    org_id = UUID(token_data["org_id"])
    role = token_data.get("role", "")
    require_read_role(role)
    allowed = await get_zone_ids_for_user(UUID(token_data["sub"]), role, org_id, db)
    code = unit_code.strip().upper()
    query = (
        select(AssetUnit).join(Store, and_(Store.id == AssetUnit.store_id, Store.org_id == org_id))
        .where(AssetUnit.org_id == org_id, AssetUnit.unit_code == code)
    )
    cond = store_scope_condition(org_id, allowed)
    if cond is not None:
        query = query.where(cond)
    unit = (await db.execute(query.order_by(AssetUnit.generation.desc()).limit(1))).scalar_one_or_none()
    if not unit:
        raise HTTPException(status_code=404, detail="No asset unit with that code")
    return await _detail(db, org_id, unit, allowed)


@router.get("/{unit_id}", response_model=UnitOut)
async def get_unit(
    unit_id: UUID,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    org_id = UUID(token_data["org_id"])
    role = token_data.get("role", "")
    require_read_role(role)
    unit = await _unit_in_scope(db, org_id, UUID(token_data["sub"]), role, unit_id)
    allowed = await get_zone_ids_for_user(UUID(token_data["sub"]), role, org_id, db)
    return await _detail(db, org_id, unit, allowed)


# ── Replace / write-off ───────────────────────────────────────────────────────

@router.post("/{unit_id}/replace", response_model=UnitOut, status_code=status.HTTP_201_CREATED)
async def replace_unit(
    unit_id: UUID,
    data: ReplaceUnit,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    """Register a new physical unit that reuses a written-off unit's exact code (generation + 1)."""
    org_id = UUID(token_data["org_id"])
    user_id = UUID(token_data["sub"])
    role = token_data.get("role", "")
    require_write_role(role)

    old = await _unit_in_scope(db, org_id, user_id, role, unit_id, lock=True)
    newer = (await db.execute(
        select(AssetUnit.id).where(
            AssetUnit.org_id == org_id, AssetUnit.unit_code == old.unit_code, AssetUnit.generation > old.generation
        ).limit(1)
    )).first()
    replaced = (await db.execute(
        select(AssetUnit.id).where(AssetUnit.org_id == org_id, AssetUnit.replaces_unit_id == old.id).limit(1)
    )).first()
    ensure_replacement_allowed(old.status, is_latest_generation=newer is None, already_replaced=replaced is not None)

    _check_condition(data.condition)
    store = await _active_store(db, org_id, data.store_id or old.store_id)

    new = AssetUnit(
        org_id=org_id, created_by=user_id, item_id=old.item_id, store_id=store.id,
        series_region_code=old.series_region_code, unit_code=old.unit_code, serial_no=old.serial_no,
        status="in_store", condition=data.condition, size=data.size if data.size is not None else old.size,
        manufacturer_serial=(data.manufacturer_serial or "").strip() or None,
        purchase_date=data.purchase_date, unit_cost=_money(data.unit_cost),
        replaces_unit_id=old.id, generation=old.generation + 1,
    )
    db.add(new)
    await db.flush()
    db.add(_event(org_id, new, "replacement_registered", None, "in_store", user_id,
                  data.notes or f"Replaces written-off unit {old.id} (generation {old.generation})"))
    db.add(_event(org_id, old, "replaced", old.status, old.status, user_id, f"Replaced by unit {new.id}"))
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="This unit has already been replaced")
    await db.refresh(new)
    return await _detail(db, org_id, new, None)      # write roles have full access


@router.post("/{unit_id}/write-off", response_model=UnitOut)
async def write_off_unit(
    unit_id: UUID,
    data: WriteOffUnit,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    """Write off one unit (in_store, damaged, lost or absconded; an issued unit must be returned first).
    Clears the holder (the event keeps the snapshot). Does not touch the count fields."""
    org_id = UUID(token_data["org_id"])
    user_id = UUID(token_data["sub"])
    role = token_data.get("role", "")
    require_write_role(role)

    unit = await _unit_in_scope(db, org_id, user_id, role, unit_id, lock=True)
    reason = ensure_write_off_allowed(unit.status, data.reason)

    previous = unit.status
    db.add(_event(org_id, unit, "written_off", previous, "written_off", user_id, reason))   # holder snapshot before clearing
    unit.status = "written_off"
    unit.holder_type = None
    unit.holder_id = None
    unit.issue_date = None
    await db.commit()
    await db.refresh(unit)
    return await _detail(db, org_id, unit, None)     # write roles have full access
