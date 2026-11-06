# Store Router

from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import and_, select, func
from pydantic import BaseModel
from typing import Optional
from datetime import datetime
from uuid import UUID

from db.dependencies import get_db
from middleware.zone_scope import get_zone_ids_for_user
from models.inventory import Store, InventoryItem, AssetUnit
from models.employee import Employee
from models.zone import Region
from utils.asset_units import OWNED_STATUSES, READ_ROLES, TRACKING_INDIVIDUAL
from utils.auth import get_token_data

router = APIRouter(prefix="/store", tags=["Store"])


class StoreUpdate(BaseModel):
    store_name: Optional[str] = None
    location: Optional[str] = None
    address: Optional[str] = None
    manager_id: Optional[UUID] = None
    phone: Optional[str] = None
    notes: Optional[str] = None
    status: Optional[str] = None


class StoreResponse(BaseModel):
    id: UUID
    org_id: UUID
    store_name: str
    location: Optional[str] = None
    address: Optional[str] = None
    manager_id: Optional[UUID] = None
    manager_name: Optional[str] = None
    phone: Optional[str] = None
    notes: Optional[str] = None
    status: str
    created_at: datetime
    # Summary
    total_item_types: int = 0
    total_units: int = 0
    total_issued: int = 0
    total_value: float = 0.0
    # Individually tracked units are included in the totals above using the same statuses as an item's derived
    # current_count (in_store, issued, damaged). Lost and absconded units are NOT added: shown separately here.
    lost_units: int = 0
    absconded_units: int = 0

    class Config:
        from_attributes = True


async def _store_in_caller_scope(db: AsyncSession, org_id, store: Store, allowed) -> bool:
    if allowed is None:
        return True
    if store.region_id is None or not allowed:
        return False
    zone_id = (await db.execute(
        select(Region.zone_id).where(Region.id == store.region_id, Region.org_id == org_id)
    )).scalar_one_or_none()
    return zone_id in allowed


async def enrich_store(db: AsyncSession, store: Store, include_units: bool = False) -> StoreResponse:
    data = StoreResponse.model_validate(store)
    if store.manager_id:
        emp = (await db.execute(
            select(Employee).where(Employee.id == store.manager_id)
        )).scalar_one_or_none()
        if emp:
            data.manager_name = f"{emp.first_name} {emp.last_name}"

    # Summary stats
    # Count-based (bulk) items only: an individually tracked item's stored counts are never maintained, its numbers
    # come from its units below.
    items_result = await db.execute(
        select(InventoryItem).where(
            InventoryItem.store_id == store.id,
            InventoryItem.status == "active",
            InventoryItem.tracking_mode != TRACKING_INDIVIDUAL,
        )
    )
    items = items_result.scalars().all()
    data.total_item_types = len(items)
    data.total_units = sum(i.current_count for i in items)
    data.total_issued = sum(i.issued_count for i in items)
    data.total_value = sum((i.unit_cost or 0) * i.current_count for i in items)

    if include_units:
        value = func.coalesce(AssetUnit.unit_cost, InventoryItem.unit_cost, 0)
        rows = (await db.execute(
            select(AssetUnit.status, func.count(AssetUnit.id), func.coalesce(func.sum(value), 0))
            .join(InventoryItem, and_(InventoryItem.id == AssetUnit.item_id, InventoryItem.org_id == store.org_id))
            .where(AssetUnit.org_id == store.org_id, AssetUnit.store_id == store.id)
            .group_by(AssetUnit.status)
        )).all()
        by_status = {status: (n, float(total or 0)) for status, n, total in rows}
        data.total_units += sum(by_status.get(s, (0, 0.0))[0] for s in OWNED_STATUSES)
        data.total_issued += by_status.get("issued", (0, 0.0))[0]
        data.total_value += sum(by_status.get(s, (0, 0.0))[1] for s in OWNED_STATUSES)
        data.lost_units = by_status.get("lost", (0, 0.0))[0]
        data.absconded_units = by_status.get("absconded", (0, 0.0))[0]
        data.total_item_types += (await db.execute(
            select(func.count(func.distinct(AssetUnit.item_id))).where(
                AssetUnit.org_id == store.org_id, AssetUnit.store_id == store.id, AssetUnit.status.in_(OWNED_STATUSES))
        )).scalar_one()
    return data


async def _units_visible(db: AsyncSession, token_data: dict, store: Store) -> bool:
    """Unit totals follow the unit endpoints: read roles only, zone managers only for stores in their zones."""
    role = token_data.get("role", "")
    if role not in READ_ROLES:
        return False
    org_id = UUID(token_data["org_id"])
    allowed = await get_zone_ids_for_user(UUID(token_data["sub"]), role, org_id, db)
    return await _store_in_caller_scope(db, org_id, store, allowed)


@router.get("", response_model=StoreResponse)
async def get_store(
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    org_id = UUID(token_data["org_id"])
    result = await db.execute(
        select(Store).where(Store.org_id == org_id).order_by(Store.created_at, Store.id).limit(1)
    )
    store = result.scalar_one_or_none()
    if not store:
        raise HTTPException(status_code=404, detail="Store not found")
    return await enrich_store(db, store, include_units=await _units_visible(db, token_data, store))


@router.patch("", response_model=StoreResponse)
async def update_store(
    data: StoreUpdate,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    org_id = UUID(token_data["org_id"])
    result = await db.execute(
        select(Store).where(Store.org_id == org_id).order_by(Store.created_at, Store.id).limit(1)
    )
    store = result.scalar_one_or_none()
    if not store:
        raise HTTPException(status_code=404, detail="Store not found")
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(store, field, value)
    await db.commit()
    await db.refresh(store)
    return await enrich_store(db, store, include_units=await _units_visible(db, token_data, store))
