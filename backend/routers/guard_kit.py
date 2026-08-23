# Guard Kit Router - defines the standard set of inventory items every guard should hold

from fastapi import APIRouter, HTTPException, status, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from pydantic import BaseModel
from typing import Optional, List, Set
from datetime import datetime
from uuid import UUID

from db.dependencies import get_db
from models.inventory import GuardKitItem, InventoryItem, AssetType
from utils.auth import get_token_data

router = APIRouter(prefix="/guard-kit", tags=["Guard Kit"])

# Roles allowed to define/edit the guard kit ("hr_admin | super_admin | md | general_manager" in the spec).
GUARD_KIT_MANAGE_ROLES = {"admin", "director", "hr"}
# Roles allowed to remove a kit item entirely ("super_admin | md" in the spec).
GUARD_KIT_DELETE_ROLES = {"admin", "director"}


# ── Schemas ───────────────────────────────────────────────────────────────────

class GuardKitItemCreate(BaseModel):
    item_id: UUID
    is_required: bool = True
    notes: Optional[str] = None


class GuardKitItemUpdate(BaseModel):
    is_required: Optional[bool] = None
    notes: Optional[str] = None


class GuardKitItemResponse(BaseModel):
    id: UUID
    org_id: UUID
    item_id: UUID
    item_name: str
    asset_type_name: Optional[str] = None
    available_count: int
    is_required: bool
    notes: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


# ── Helpers ───────────────────────────────────────────────────────────────────

def _to_response(kit_item: GuardKitItem, item: Optional[InventoryItem], asset_type_name: Optional[str]) -> GuardKitItemResponse:
    available = max(0, item.current_count - item.issued_count) if item else 0
    return GuardKitItemResponse.model_validate({
        "id": kit_item.id,
        "org_id": kit_item.org_id,
        "item_id": kit_item.item_id,
        "item_name": kit_item.item_name,
        "asset_type_name": asset_type_name,
        "available_count": available,
        "is_required": kit_item.is_required,
        "notes": kit_item.notes,
        "created_at": kit_item.created_at,
    })


async def _enrich(db: AsyncSession, kit_items: List[GuardKitItem]) -> List[GuardKitItemResponse]:
    item_ids = {k.item_id for k in kit_items}
    item_map = {}
    type_map = {}
    if item_ids:
        ir = await db.execute(select(InventoryItem).where(InventoryItem.id.in_(item_ids)))
        items = ir.scalars().all()
        item_map = {i.id: i for i in items}
        type_ids = {i.asset_type_id for i in items}
        if type_ids:
            tr = await db.execute(select(AssetType).where(AssetType.id.in_(type_ids)))
            type_map = {t.id: t.type_name for t in tr.scalars().all()}

    responses = []
    for k in kit_items:
        item = item_map.get(k.item_id)
        asset_type_name = type_map.get(item.asset_type_id) if item else None
        responses.append(_to_response(k, item, asset_type_name))
    return responses


def build_kit_summary(kit_items: List[GuardKitItem], issued_item_ids: Set[UUID]) -> dict:
    """Compute a guard's kit completeness given the org's kit definition and the
    set of kit item_ids currently actively issued to that guard."""
    required_kit_items = [k for k in kit_items if k.is_required]
    optional_kit_items = [k for k in kit_items if not k.is_required]

    total_kit_items = len(kit_items)
    required_count = len(required_kit_items)
    issued_kit_items = sum(1 for k in kit_items if k.item_id in issued_item_ids)
    issued_required = sum(1 for k in required_kit_items if k.item_id in issued_item_ids)

    return {
        "total_kit_items": total_kit_items,
        "required_items": required_count,
        "issued_kit_items": issued_kit_items,
        "issued_required": issued_required,
        "kit_score": f"{issued_kit_items}/{total_kit_items}",
        "required_score": f"{issued_required}/{required_count}",
        "kit_complete": total_kit_items > 0 and issued_kit_items == total_kit_items,
        "missing_required": [
            {"item_id": k.item_id, "item_name": k.item_name}
            for k in required_kit_items if k.item_id not in issued_item_ids
        ],
        "missing_optional": [
            {"item_id": k.item_id, "item_name": k.item_name}
            for k in optional_kit_items if k.item_id not in issued_item_ids
        ],
    }


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.get("", response_model=List[GuardKitItemResponse])
async def list_guard_kit_items(
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    org_id = UUID(token_data["org_id"])
    result = await db.execute(
        select(GuardKitItem)
        .where(GuardKitItem.org_id == org_id)
        .order_by(GuardKitItem.is_required.desc(), GuardKitItem.item_name)
    )
    return await _enrich(db, result.scalars().all())


@router.post("", response_model=GuardKitItemResponse, status_code=status.HTTP_201_CREATED)
async def create_guard_kit_item(
    data: GuardKitItemCreate,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    org_id = UUID(token_data["org_id"])
    user_id = UUID(token_data["sub"])
    role = token_data.get("role", "")
    if role not in GUARD_KIT_MANAGE_ROLES:
        raise HTTPException(status_code=403, detail="Not authorized to manage the guard kit")

    item = (
        await db.execute(select(InventoryItem).where(InventoryItem.id == data.item_id, InventoryItem.org_id == org_id))
    ).scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail="Inventory item not found")

    existing = (
        await db.execute(
            select(GuardKitItem).where(GuardKitItem.org_id == org_id, GuardKitItem.item_id == data.item_id)
        )
    ).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=400, detail="Item is already part of the guard kit")

    kit_item = GuardKitItem(
        org_id=org_id,
        item_id=item.id,
        item_name=item.item_name,
        is_required=data.is_required,
        notes=data.notes,
        created_by=user_id,
    )
    db.add(kit_item)
    await db.commit()
    await db.refresh(kit_item)

    at = (await db.execute(select(AssetType).where(AssetType.id == item.asset_type_id))).scalar_one_or_none()
    return _to_response(kit_item, item, at.type_name if at else None)


@router.patch("/{kit_item_id}", response_model=GuardKitItemResponse)
async def update_guard_kit_item(
    kit_item_id: UUID,
    data: GuardKitItemUpdate,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    org_id = UUID(token_data["org_id"])
    role = token_data.get("role", "")
    if role not in GUARD_KIT_MANAGE_ROLES:
        raise HTTPException(status_code=403, detail="Not authorized to manage the guard kit")

    kit_item = (
        await db.execute(select(GuardKitItem).where(GuardKitItem.id == kit_item_id, GuardKitItem.org_id == org_id))
    ).scalar_one_or_none()
    if not kit_item:
        raise HTTPException(status_code=404, detail="Guard kit item not found")

    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(kit_item, field, value)
    await db.commit()
    await db.refresh(kit_item)

    item = (await db.execute(select(InventoryItem).where(InventoryItem.id == kit_item.item_id))).scalar_one_or_none()
    at = (
        (await db.execute(select(AssetType).where(AssetType.id == item.asset_type_id))).scalar_one_or_none()
        if item else None
    )
    return _to_response(kit_item, item, at.type_name if at else None)


@router.delete("/{kit_item_id}")
async def delete_guard_kit_item(
    kit_item_id: UUID,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    org_id = UUID(token_data["org_id"])
    role = token_data.get("role", "")
    if role not in GUARD_KIT_DELETE_ROLES:
        raise HTTPException(status_code=403, detail="Not authorized to delete guard kit items")

    kit_item = (
        await db.execute(select(GuardKitItem).where(GuardKitItem.id == kit_item_id, GuardKitItem.org_id == org_id))
    ).scalar_one_or_none()
    if not kit_item:
        raise HTTPException(status_code=404, detail="Guard kit item not found")

    await db.delete(kit_item)
    await db.commit()
    return {"message": "Guard kit item removed"}
