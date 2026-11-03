"""Site scope: None means unrestricted; [] means no assigned sites."""
from uuid import UUID
from fastapi import HTTPException
from sqlalchemy import select
from models.auth import User
from models.site import Site
from models.user_site_assignment import UserSiteAssignment


async def get_site_ids_for_user(user_id, role, org_id, db):
    if role != "site_manager":
        return None
    return list((await db.execute(
        select(UserSiteAssignment.site_id).join(Site, Site.id == UserSiteAssignment.site_id).where(
            UserSiteAssignment.user_id == user_id,
            UserSiteAssignment.org_id == org_id,
            UserSiteAssignment.status == "active",
            Site.org_id == org_id,
        )
    )).scalars().all())


async def get_user_site_ids(user_id, db):
    user = (await db.execute(select(User).where(User.id == UUID(str(user_id))))).scalar_one_or_none()
    if user is None:
        raise HTTPException(404, "User not found")
    return await get_site_ids_for_user(user.id, user.role, user.org_id, db)


async def require_site_access(site_id, user_id, role, org_id, db):
    allowed = await get_site_ids_for_user(user_id, role, org_id, db)
    if allowed is not None and site_id not in allowed:
        raise HTTPException(403, "Not authorized for this site")
