"""Zone scoping for stores and asset units.

A store is in a zone through its region (stores.region_id -> regions.zone_id). A store with no region
(the central store) belongs to no zone, so zone managers never see it (same rule as other region-less data).
`allowed_zone_ids` comes from get_zone_ids_for_user: None = full access, [] = no zones.
"""
from typing import List, Optional
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import false, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.inventory import Store
from models.zone import Region


def store_scope_condition(org_id: UUID, allowed_zone_ids: Optional[List[UUID]]):
    """SQL condition on the Store entity, or None when the caller has full access."""
    if allowed_zone_ids is None:
        return None
    if not allowed_zone_ids:
        return false()
    return Store.region_id.in_(
        select(Region.id).where(Region.org_id == org_id, Region.zone_id.in_(allowed_zone_ids))
    )


async def require_store_in_scope(
    db: AsyncSession, org_id: UUID, store: Store, allowed_zone_ids: Optional[List[UUID]]
) -> None:
    """403 unless the caller may see this store."""
    if allowed_zone_ids is None:
        return
    if store.region_id is not None and allowed_zone_ids:
        zone_id = (await db.execute(
            select(Region.zone_id).where(Region.id == store.region_id, Region.org_id == org_id)
        )).scalar_one_or_none()
        if zone_id in allowed_zone_ids:
            return
    raise HTTPException(status_code=403, detail="Not authorized for this store")
