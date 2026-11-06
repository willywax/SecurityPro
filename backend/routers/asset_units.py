# Asset units router - individually tracked units (Phase 1: register, replace, write-off, read).
# Static paths (/register, /summary) are declared before /{unit_id}.

from fastapi import APIRouter, HTTPException, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import IntegrityError
from sqlalchemy import select, func, or_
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
from utils.asset_units import (
    MAX_REGISTER_QUANTITY, TRACKING_INDIVIDUAL, UNIT_CONDITIONS,
    allocate_serial_block, ensure_replacement_allowed, ensure_write_off_allowed,
    format_unit_code, normalize_code, require_read_role, require_write_role,
)
from utils.auth import get_token_data

router = APIRouter(prefix="/asset-units", tags=["Asset Units"])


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


class UnitEventOut(BaseModel):
    id: UUID
    event_type: str
    from_status: Optional[str] = None
    to_status: Optional[str] = None
    holder_type: Optional[str] = None
    holder_id: Optional[UUID] = None
    store_id: Optional[UUID] = None
    actor_id: Optional[UUID] = None
    actor_name: Optional[str] = None
    notes: Optional[str] = None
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
    size: Optional[str] = None
    manufacturer_serial: Optional[str] = None
    purchase_date: Optional[date] = None
    unit_cost: Optional[float] = None
    replaces_unit_id: Optional[UUID] = None
    generation: int
    created_at: datetime
    events: List[UnitEventOut] = []


class RegisterResult(BaseModel):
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
    return [
        UnitOut(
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
    return [
        UnitEventOut(
            id=e.id, event_type=e.event_type, from_status=e.from_status, to_status=e.to_status,
            holder_type=e.holder_type, holder_id=e.holder_id, store_id=e.store_id, actor_id=e.actor_id,
            actor_name=names.get(e.actor_id), notes=e.notes, created_at=e.created_at,
        )
        for e in events
    ]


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
    out = (await _build(db, org_id, [unit]))[0]
    out.events = await _events_for(db, org_id, unit.id)
    return out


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
    out = (await _build(db, org_id, [new]))[0]
    out.events = await _events_for(db, org_id, new.id)
    return out


@router.post("/{unit_id}/write-off", response_model=UnitOut)
async def write_off_unit(
    unit_id: UUID,
    data: WriteOffUnit,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    """Write off one unit (in_store or damaged only). Does not touch the count fields."""
    org_id = UUID(token_data["org_id"])
    user_id = UUID(token_data["sub"])
    role = token_data.get("role", "")
    require_write_role(role)

    unit = await _unit_in_scope(db, org_id, user_id, role, unit_id, lock=True)
    reason = ensure_write_off_allowed(unit.status, data.reason)

    previous = unit.status
    unit.status = "written_off"
    unit.holder_type = None
    unit.holder_id = None
    db.add(_event(org_id, unit, "written_off", previous, "written_off", user_id, reason))
    await db.commit()
    await db.refresh(unit)
    out = (await _build(db, org_id, [unit]))[0]
    out.events = await _events_for(db, org_id, unit.id)
    return out
