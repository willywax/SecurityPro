# Stores router - one store per region plus an optional central (regionless) store.
# The legacy singleton endpoints stay in routers/store.py (`/store`).

from fastapi import APIRouter, HTTPException, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import IntegrityError
from sqlalchemy import and_, select, func
from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime
from uuid import UUID

from db.dependencies import get_db
from middleware.store_scope import store_scope_condition, require_store_in_scope
from middleware.zone_scope import get_zone_ids_for_user
from models.employee import Employee
from models.inventory import Store, AssetUnit, InventoryItem
from models.zone import Region
from utils.asset_units import OWNED_STATUSES, require_read_role, require_write_role
from utils.auth import get_token_data

router = APIRouter(prefix="/stores", tags=["Stores"])

STORE_STATUSES = {"active", "inactive"}


class StoreCreate(BaseModel):
    store_name: str
    region_id: Optional[UUID] = None     # None = central store (at most one per org)
    manager_id: Optional[UUID] = None
    location: Optional[str] = None
    address: Optional[str] = None
    phone: Optional[str] = None
    notes: Optional[str] = None


class StoreUpdate(BaseModel):
    store_name: Optional[str] = None
    region_id: Optional[UUID] = None     # send null to make it the central store
    manager_id: Optional[UUID] = None
    location: Optional[str] = None
    address: Optional[str] = None
    phone: Optional[str] = None
    notes: Optional[str] = None
    status: Optional[str] = None


class StoreOut(BaseModel):
    id: UUID
    org_id: UUID
    store_name: str
    region_id: Optional[UUID] = None
    region_name: Optional[str] = None
    region_code: Optional[str] = None
    zone_id: Optional[UUID] = None
    manager_id: Optional[UUID] = None
    manager_name: Optional[str] = None
    location: Optional[str] = None
    address: Optional[str] = None
    phone: Optional[str] = None
    notes: Optional[str] = None
    status: str
    unit_count: int = 0                  # every registered unit row, including written-off ones
    # Same statuses as an item's derived current_count (in_store, issued, damaged); lost/absconded shown separately.
    owned_unit_count: int = 0
    issued_unit_count: int = 0
    lost_unit_count: int = 0
    absconded_unit_count: int = 0
    unit_value: float = 0.0              # value of the owned units (unit cost, else item cost)
    created_at: datetime


async def _build(db: AsyncSession, org_id: UUID, stores: List[Store]) -> List[StoreOut]:
    """Batched enrichment (regions, managers, unit counts)."""
    if not stores:
        return []
    region_ids = {s.region_id for s in stores if s.region_id}
    manager_ids = {s.manager_id for s in stores if s.manager_id}
    regions = {}
    if region_ids:
        rows = await db.execute(select(Region).where(Region.org_id == org_id, Region.id.in_(region_ids)))
        regions = {r.id: r for r in rows.scalars().all()}
    managers = {}
    if manager_ids:
        rows = await db.execute(select(Employee).where(Employee.org_id == org_id, Employee.id.in_(manager_ids)))
        managers = {e.id: f"{e.first_name} {e.last_name}" for e in rows.scalars().all()}
    value = func.coalesce(AssetUnit.unit_cost, InventoryItem.unit_cost, 0)
    per_status: dict = {}
    for sid, st, n, total in (await db.execute(
        select(AssetUnit.store_id, AssetUnit.status, func.count(AssetUnit.id), func.coalesce(func.sum(value), 0))
        .join(InventoryItem, and_(InventoryItem.id == AssetUnit.item_id, InventoryItem.org_id == org_id))
        .where(AssetUnit.org_id == org_id, AssetUnit.store_id.in_([s.id for s in stores]))
        .group_by(AssetUnit.store_id, AssetUnit.status)
    )).all():
        per_status.setdefault(sid, {})[st] = (n, float(total or 0))
    out = []
    for s in stores:
        region = regions.get(s.region_id)
        st = per_status.get(s.id, {})
        count = lambda status: st.get(status, (0, 0.0))[0]  # noqa: E731
        out.append(StoreOut(
            id=s.id, org_id=s.org_id, store_name=s.store_name,
            region_id=s.region_id,
            region_name=region.region_name if region else None,
            region_code=region.region_code if region else None,
            zone_id=region.zone_id if region else None,
            manager_id=s.manager_id, manager_name=managers.get(s.manager_id),
            location=s.location, address=s.address, phone=s.phone, notes=s.notes,
            status=s.status, unit_count=sum(n for n, _ in st.values()),
            owned_unit_count=sum(count(x) for x in OWNED_STATUSES), issued_unit_count=count("issued"),
            lost_unit_count=count("lost"), absconded_unit_count=count("absconded"),
            unit_value=sum(st.get(x, (0, 0.0))[1] for x in OWNED_STATUSES), created_at=s.created_at,
        ))
    return out


async def _get_store_or_404(db: AsyncSession, org_id: UUID, store_id: UUID) -> Store:
    store = (await db.execute(
        select(Store).where(Store.id == store_id, Store.org_id == org_id)
    )).scalar_one_or_none()
    if not store:
        raise HTTPException(status_code=404, detail="Store not found")
    return store


async def _check_region_free(db: AsyncSession, org_id: UUID, region_id: Optional[UUID], exclude_id: Optional[UUID]) -> None:
    """One store per region; at most one central store (no region)."""
    if region_id is not None:
        region = (await db.execute(
            select(Region.id).where(Region.id == region_id, Region.org_id == org_id)
        )).first()
        if not region:
            raise HTTPException(status_code=404, detail="Region not found")
    query = select(Store.id).where(Store.org_id == org_id)
    query = query.where(Store.region_id == region_id) if region_id is not None else query.where(Store.region_id.is_(None))
    if exclude_id is not None:
        query = query.where(Store.id != exclude_id)
    if (await db.execute(query.limit(1))).first():
        raise HTTPException(
            status_code=409,
            detail="That region already has a store" if region_id is not None else "A central store already exists",
        )


async def _check_manager(db: AsyncSession, org_id: UUID, manager_id: Optional[UUID]) -> None:
    if manager_id is None:
        return
    found = (await db.execute(
        select(Employee.id).where(Employee.id == manager_id, Employee.org_id == org_id)
    )).first()
    if not found:
        raise HTTPException(status_code=404, detail="Manager (employee) not found")


@router.get("", response_model=List[StoreOut])
async def list_stores(
    status_filter: Optional[str] = Query(None),
    region_id: Optional[UUID] = Query(None),
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    org_id = UUID(token_data["org_id"])
    role = token_data.get("role", "")
    require_read_role(role)
    allowed = await get_zone_ids_for_user(UUID(token_data["sub"]), role, org_id, db)

    query = select(Store).where(Store.org_id == org_id)
    cond = store_scope_condition(org_id, allowed)
    if cond is not None:
        query = query.where(cond)
    if status_filter:
        query = query.where(Store.status == status_filter)
    if region_id:
        query = query.where(Store.region_id == region_id)
    stores = (await db.execute(query.order_by(Store.store_name, Store.id))).scalars().all()
    return await _build(db, org_id, stores)


@router.post("", response_model=StoreOut, status_code=status.HTTP_201_CREATED)
async def create_store(
    data: StoreCreate,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    org_id = UUID(token_data["org_id"])
    require_write_role(token_data.get("role", ""))
    name = data.store_name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Store name is required")
    await _check_region_free(db, org_id, data.region_id, None)
    await _check_manager(db, org_id, data.manager_id)

    store = Store(
        org_id=org_id, created_by=UUID(token_data["sub"]), store_name=name, region_id=data.region_id,
        manager_id=data.manager_id, location=data.location, address=data.address, phone=data.phone,
        notes=data.notes, status="active",
    )
    db.add(store)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="That region already has a store")
    await db.refresh(store)
    return (await _build(db, org_id, [store]))[0]


@router.get("/{store_id}", response_model=StoreOut)
async def get_store_detail(
    store_id: UUID,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    org_id = UUID(token_data["org_id"])
    role = token_data.get("role", "")
    require_read_role(role)
    store = await _get_store_or_404(db, org_id, store_id)
    allowed = await get_zone_ids_for_user(UUID(token_data["sub"]), role, org_id, db)
    await require_store_in_scope(db, org_id, store, allowed)
    return (await _build(db, org_id, [store]))[0]


@router.patch("/{store_id}", response_model=StoreOut)
async def update_store(
    store_id: UUID,
    data: StoreUpdate,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    org_id = UUID(token_data["org_id"])
    require_write_role(token_data.get("role", ""))
    store = await _get_store_or_404(db, org_id, store_id)
    fields = data.model_dump(exclude_unset=True)

    if "store_name" in fields:
        fields["store_name"] = (fields["store_name"] or "").strip()
        if not fields["store_name"]:
            raise HTTPException(status_code=400, detail="Store name is required")
    if "status" in fields and fields["status"] not in STORE_STATUSES:
        raise HTTPException(status_code=400, detail="status must be 'active' or 'inactive'")
    if "manager_id" in fields:
        await _check_manager(db, org_id, fields["manager_id"])
    if "region_id" in fields and fields["region_id"] != store.region_id:
        has_units = (await db.execute(
            select(AssetUnit.id).where(AssetUnit.org_id == org_id, AssetUnit.store_id == store.id).limit(1)
        )).first()
        if has_units:
            raise HTTPException(status_code=409, detail="A store that holds units cannot change region")
        await _check_region_free(db, org_id, fields["region_id"], store.id)

    for field, value in fields.items():
        setattr(store, field, value)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="That region already has a store")
    await db.refresh(store)
    return (await _build(db, org_id, [store]))[0]
