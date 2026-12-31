from middleware.site_scope import get_site_ids_for_user
# Site Router - CRUD operations for Site management module - Migrated to SQLAlchemy

from fastapi import APIRouter, HTTPException, status, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from sqlalchemy.orm import selectinload
from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime, timezone, date
from uuid import UUID
import uuid

from db.dependencies import get_db
from models.site import Site
from models.client import Client
from models.zone import Region, Zone
from models.enums import SiteStatus
from utils.auth import get_token_data

router = APIRouter(prefix="/sites", tags=["Sites"])

APPROVER_ROLES = {"admin", "director", "manager"}


# ============ SCHEMAS ============

class SiteCreate(BaseModel):
    client_id: UUID
    site_name: str
    region_id: Optional[UUID] = None
    region: Optional[str] = None
    district: Optional[str] = None
    ward: Optional[str] = None
    address: Optional[str] = None
    contact_person: Optional[str] = None
    contact_phone: Optional[str] = None
    status: SiteStatus = SiteStatus.ACTIVE
    notes: Optional[str] = None


class SiteUpdate(BaseModel):
    client_id: Optional[UUID] = None
    site_name: Optional[str] = None
    region_id: Optional[UUID] = None
    region: Optional[str] = None
    district: Optional[str] = None
    ward: Optional[str] = None
    address: Optional[str] = None
    contact_person: Optional[str] = None
    contact_phone: Optional[str] = None
    status: Optional[SiteStatus] = None
    notes: Optional[str] = None


class SiteResponse(BaseModel):
    id: UUID
    org_id: UUID
    site_id: str
    client_id: UUID
    client_name: Optional[str] = None
    site_name: str
    region_id: Optional[UUID] = None
    region_name: Optional[str] = None
    zone_name: Optional[str] = None
    region: Optional[str] = None
    district: Optional[str] = None
    ward: Optional[str] = None
    address: Optional[str] = None
    contact_person: Optional[str] = None
    contact_phone: Optional[str] = None
    status: SiteStatus
    notes: Optional[str] = None
    # deactivation workflow
    deactivation_status: Optional[str] = None
    deactivation_requested_by: Optional[UUID] = None
    deactivation_requested_at: Optional[datetime] = None
    deactivation_reason: Optional[str] = None
    deactivation_approved_by: Optional[UUID] = None
    deactivation_approved_at: Optional[datetime] = None
    created_at: datetime
    updated_at: Optional[datetime] = None
    created_by: Optional[UUID] = None

    class Config:
        from_attributes = True


class SiteListResponse(BaseModel):
    sites: List[SiteResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class MessageResponse(BaseModel):
    message: str


# ============ HELPERS ============

async def enrich_site(db: AsyncSession, site: Site, client=None) -> SiteResponse:
    """Enrich a site with client name and region/zone names."""
    data = SiteResponse.model_validate(site)
    if client:
        data.client_name = client.client_name
    elif site.client_id:
        c = (await db.execute(select(Client).where(Client.id == site.client_id))).scalar_one_or_none()
        if c:
            data.client_name = c.client_name
    if site.region_id:
        region = (await db.execute(select(Region).where(Region.id == site.region_id))).scalar_one_or_none()
        if region:
            data.region_name = region.region_name
            zone = (await db.execute(select(Zone).where(Zone.id == region.zone_id))).scalar_one_or_none()
            if zone:
                data.zone_name = zone.zone_name
    return data


async def generate_site_id(db: AsyncSession, org_id: UUID) -> str:
    """Generate auto-incrementing site ID like SITE001"""
    result = await db.execute(
        select(Site.site_id)
        .where(Site.org_id == org_id)
        .where(Site.site_id.like("SITE%"))
        .order_by(Site.site_id.desc())
        .limit(1)
    )
    last_id = result.scalar_one_or_none()

    if last_id:
        try:
            num = int(last_id.replace("SITE", ""))
            return f"SITE{str(num + 1).zfill(3)}"
        except ValueError:
            return "SITE001"
    return "SITE001"


# ============ CRUD ENDPOINTS ============

@router.post("", response_model=SiteResponse, status_code=status.HTTP_201_CREATED)
async def create_site(
    site: SiteCreate,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data)
):
    """Create a new site"""
    org_id = UUID(token_data.get("org_id"))
    user_id = UUID(token_data.get("sub"))

    # Verify client exists
    client_result = await db.execute(
        select(Client).where(Client.id == site.client_id, Client.org_id == org_id)
    )
    client = client_result.scalar_one_or_none()
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")

    # Generate site ID
    site_id = await generate_site_id(db, org_id)

    # Create site
    new_site = Site(
        org_id=org_id,
        site_id=site_id,
        created_by=user_id,
        **site.model_dump()
    )

    db.add(new_site)
    await db.commit()
    await db.refresh(new_site)

    return await enrich_site(db, new_site, client)


@router.get("", response_model=SiteListResponse)
async def get_sites(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    search: Optional[str] = None,
    client_id: Optional[UUID] = None,
    status_filter: Optional[SiteStatus] = None,
    region_id: Optional[UUID] = None,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data)
):
    """Get all sites with pagination and filters"""
    from middleware.zone_scope import get_zone_ids_for_user

    org_id = UUID(token_data.get("org_id"))
    user_id = UUID(token_data.get("sub"))
    role = token_data.get("role", "")

    # Base query
    query = select(Site).where(Site.org_id == org_id)
    site_ids = await get_site_ids_for_user(user_id, role, org_id, db)
    if site_ids is not None:
        query = query.where(Site.id.in_(site_ids))

    # Zone-based data scoping
    allowed_zone_ids = await get_zone_ids_for_user(user_id, role, org_id, db)
    if allowed_zone_ids is not None:
        scoped_region_ids = select(Region.id).where(
            Region.zone_id.in_(allowed_zone_ids), Region.org_id == org_id
        )
        query = query.where(Site.region_id.in_(scoped_region_ids))

    # Apply filters
    if search:
        query = query.where(
            (Site.site_name.ilike(f"%{search}%")) |
            (Site.site_id.ilike(f"%{search}%"))
        )
    if client_id:
        query = query.where(Site.client_id == client_id)
    if status_filter:
        query = query.where(Site.status == status_filter)
    if region_id:
        query = query.where(Site.region_id == region_id)

    # Count total
    count_query = select(func.count()).select_from(query.subquery())
    total_result = await db.execute(count_query)
    total = total_result.scalar()

    # Paginate
    query = query.order_by(Site.created_at.desc())
    query = query.offset((page - 1) * page_size).limit(page_size)

    result = await db.execute(query)
    sites = result.scalars().all()

    # Batch-load related data to avoid N+1 queries
    client_ids = {s.client_id for s in sites if s.client_id}
    region_ids_set = {s.region_id for s in sites if s.region_id}

    clients_map: dict = {}
    if client_ids:
        c_res = await db.execute(select(Client).where(Client.id.in_(client_ids)))
        for c in c_res.scalars().all():
            clients_map[c.id] = c

    regions_map: dict = {}
    zone_ids_set: set = set()
    if region_ids_set:
        r_res = await db.execute(select(Region).where(Region.id.in_(region_ids_set)))
        for r in r_res.scalars().all():
            regions_map[r.id] = r
            if r.zone_id:
                zone_ids_set.add(r.zone_id)

    zones_map: dict = {}
    if zone_ids_set:
        z_res = await db.execute(select(Zone).where(Zone.id.in_(zone_ids_set)))
        for z in z_res.scalars().all():
            zones_map[z.id] = z

    def _build(site: Site) -> SiteResponse:
        data = SiteResponse.model_validate(site)
        client = clients_map.get(site.client_id)
        if client:
            data.client_name = client.client_name
        region = regions_map.get(site.region_id) if site.region_id else None
        if region:
            data.region_name = region.region_name
            zone = zones_map.get(region.zone_id)
            if zone:
                data.zone_name = zone.zone_name
        return data

    site_responses = [_build(s) for s in sites]

    return SiteListResponse(
        sites=site_responses,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=(total + page_size - 1) // page_size
    )


@router.get("/{site_id}", response_model=SiteResponse)
async def get_site(
    site_id: UUID,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data)
):
    """Get a single site by ID"""
    org_id = UUID(token_data.get("org_id"))

    result = await db.execute(
        select(Site).where(Site.id == site_id, Site.org_id == org_id)
    )
    site = result.scalar_one_or_none()

    if not site:
        raise HTTPException(status_code=404, detail="Site not found")

    return await enrich_site(db, site)


@router.put("/{site_id}", response_model=SiteResponse)
async def update_site(
    site_id: UUID,
    site_update: SiteUpdate,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data)
):
    """Update a site"""
    org_id = UUID(token_data.get("org_id"))

    result = await db.execute(
        select(Site).where(Site.id == site_id, Site.org_id == org_id)
    )
    site = result.scalar_one_or_none()

    if not site:
        raise HTTPException(status_code=404, detail="Site not found")

    # If client_id is being updated, verify it exists
    if site_update.client_id:
        client_result = await db.execute(
            select(Client).where(Client.id == site_update.client_id, Client.org_id == org_id)
        )
        client = client_result.scalar_one_or_none()
        if not client:
            raise HTTPException(status_code=404, detail="Client not found")

    # Update fields
    update_data = site_update.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(site, field, value)

    await db.commit()
    await db.refresh(site)

    return await enrich_site(db, site)


@router.delete("/{site_id}", response_model=MessageResponse)
async def delete_site(
    site_id: UUID,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data)
):
    """Delete a site"""
    org_id = UUID(token_data.get("org_id"))

    result = await db.execute(
        select(Site).where(Site.id == site_id, Site.org_id == org_id)
    )
    site = result.scalar_one_or_none()

    if not site:
        raise HTTPException(status_code=404, detail="Site not found")

    await db.delete(site)
    await db.commit()

    return MessageResponse(message="Site deleted successfully")


# ============ DEACTIVATION WORKFLOW ENDPOINTS ============

class DeactivationRequestBody(BaseModel):
    reason: str = Field(..., min_length=20)


class DeactivationRejectBody(BaseModel):
    reason: str = Field(..., min_length=1)


async def _notify_approvers(db: AsyncSession, org_id: UUID, site: Site, requester_name: str, title: str, message: str, action_url: str):
    """Create a notification for every user with an approver role."""
    from models.auth import User
    from models.notification import Notification

    approvers = (await db.execute(
        select(User).where(
            User.org_id == org_id,
            User.role.in_(list(APPROVER_ROLES)),
            User.is_active == True,
        )
    )).scalars().all()

    for approver in approvers:
        db.add(Notification(
            org_id=org_id,
            user_id=approver.id,
            type="site_deactivation_request",
            title=title,
            message=message,
            reference_type="site",
            reference_id=site.id,
            action_url=action_url,
            requires_action=True,
            created_by=site.deactivation_requested_by,
        ))


async def _notify_user(db: AsyncSession, org_id: UUID, target_user_id: UUID, notif_type: str, title: str, message: str, action_url: str, created_by: UUID):
    """Create a notification for a single user."""
    from models.notification import Notification

    db.add(Notification(
        org_id=org_id,
        user_id=target_user_id,
        type=notif_type,
        title=title,
        message=message,
        reference_type="site",
        action_url=action_url,
        created_by=created_by,
    ))


@router.post("/{site_id}/request-deactivation", response_model=SiteResponse)
async def request_deactivation(
    site_id: UUID,
    body: DeactivationRequestBody,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    """Any authenticated user may request site deactivation."""
    from models.auth import User

    org_id = UUID(token_data.get("org_id"))
    user_id = UUID(token_data.get("sub"))

    site = (await db.execute(
        select(Site).where(Site.id == site_id, Site.org_id == org_id)
    )).scalar_one_or_none()
    if not site:
        raise HTTPException(status_code=404, detail="Site not found")
    if site.status != SiteStatus.ACTIVE:
        raise HTTPException(status_code=400, detail="Site must be active to request deactivation")
    if site.deactivation_status == "pending_approval":
        raise HTTPException(status_code=400, detail="A deactivation request is already pending for this site")

    requester = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    requester_name = f"{requester.first_name} {requester.last_name}".strip() if requester else "Unknown"

    site.deactivation_status = "pending_approval"
    site.deactivation_requested_by = user_id
    site.deactivation_requested_at = datetime.now(timezone.utc)
    site.deactivation_reason = body.reason

    await _notify_approvers(
        db, org_id, site, requester_name,
        title="Site Deactivation Request",
        message=f"{requester_name} requested deactivation of {site.site_name}: {body.reason}",
        action_url=f"/sites/{site_id}",
    )

    await db.commit()
    await db.refresh(site)
    return await enrich_site(db, site)


@router.post("/{site_id}/approve-deactivation", response_model=SiteResponse)
async def approve_deactivation(
    site_id: UUID,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    """Approve a pending deactivation request — approver roles only."""
    from models.auth import User
    from models.allocation import EmployeeSiteAllocation
    from models.employee import Employee
    from services.leave_service import close_allocation, local_today, lock_schedule, open_allocations, sync_current_sites

    org_id = UUID(token_data.get("org_id"))
    user_id = UUID(token_data.get("sub"))
    role = token_data.get("role", "")

    if role not in APPROVER_ROLES:
        raise HTTPException(status_code=403, detail="Only admins, directors, or managers may approve deactivation")
    await lock_schedule(db, org_id)

    site = (await db.execute(
        select(Site).where(Site.id == site_id, Site.org_id == org_id)
    )).scalar_one_or_none()
    if not site:
        raise HTTPException(status_code=404, detail="Site not found")
    if site.deactivation_status != "pending_approval":
        raise HTTPException(status_code=400, detail="No pending deactivation request for this site")

    approver = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    approver_name = f"{approver.first_name} {approver.last_name}".strip() if approver else "Unknown"

    # Deactivate site
    site.status = SiteStatus.INACTIVE
    site.deactivation_status = "approved"
    site.deactivation_approved_by = user_id
    site.deactivation_approved_at = datetime.now(timezone.utc)

    # End ALL open allocations for this site today; ones that have not started are cancelled
    today = local_today()
    allocs = (await db.execute(
        select(EmployeeSiteAllocation).where(
            EmployeeSiteAllocation.org_id == org_id,
            EmployeeSiteAllocation.site_id == site_id,
            open_allocations(today),
        )
    )).scalars().all()

    employee_ids = [a.employee_id for a in allocs]
    for alloc in allocs:
        close_allocation(alloc, today)

    if employee_ids:
        employees = (await db.execute(
            select(Employee).where(Employee.id.in_(employee_ids), Employee.org_id == org_id)
        )).scalars().all()
        for emp in employees:
            if emp.current_site_id == site_id:
                emp.current_site_id = None
        await db.flush()
        await sync_current_sites(db, org_id, employees)

    # Notify original requester
    if site.deactivation_requested_by:
        await _notify_user(
            db, org_id, site.deactivation_requested_by,
            notif_type="site_deactivation_approved",
            title="Deactivation Approved",
            message=f"{approver_name} approved deactivation of {site.site_name}",
            action_url=f"/sites/{site_id}",
            created_by=user_id,
        )

    await db.commit()
    await db.refresh(site)
    return await enrich_site(db, site)


@router.post("/{site_id}/reject-deactivation", response_model=SiteResponse)
async def reject_deactivation(
    site_id: UUID,
    body: DeactivationRejectBody,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    """Reject a pending deactivation request — approver roles only."""
    from models.auth import User

    org_id = UUID(token_data.get("org_id"))
    user_id = UUID(token_data.get("sub"))
    role = token_data.get("role", "")

    if role not in APPROVER_ROLES:
        raise HTTPException(status_code=403, detail="Only admins, directors, or managers may reject deactivation")

    site = (await db.execute(
        select(Site).where(Site.id == site_id, Site.org_id == org_id)
    )).scalar_one_or_none()
    if not site:
        raise HTTPException(status_code=404, detail="Site not found")
    if site.deactivation_status != "pending_approval":
        raise HTTPException(status_code=400, detail="No pending deactivation request for this site")

    requester_id = site.deactivation_requested_by

    # Clear deactivation fields
    site.deactivation_status = None
    site.deactivation_requested_by = None
    site.deactivation_requested_at = None
    site.deactivation_reason = None

    # Notify requester
    if requester_id:
        await _notify_user(
            db, org_id, requester_id,
            notif_type="site_deactivation_rejected",
            title="Deactivation Rejected",
            message=f"Deactivation of {site.site_name} was rejected: {body.reason}",
            action_url=f"/sites/{site_id}",
            created_by=user_id,
        )

    await db.commit()
    await db.refresh(site)
    return await enrich_site(db, site)


@router.post("/{site_id}/reactivate", response_model=SiteResponse)
async def reactivate_site(
    site_id: UUID,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    """Reactivate an inactive site — approver roles only."""
    org_id = UUID(token_data.get("org_id"))
    role = token_data.get("role", "")

    if role not in APPROVER_ROLES:
        raise HTTPException(status_code=403, detail="Only admins, directors, or managers may reactivate sites")

    site = (await db.execute(
        select(Site).where(Site.id == site_id, Site.org_id == org_id)
    )).scalar_one_or_none()
    if not site:
        raise HTTPException(status_code=404, detail="Site not found")
    if site.status != SiteStatus.INACTIVE:
        raise HTTPException(status_code=400, detail="Site is not inactive")

    site.status = SiteStatus.ACTIVE
    site.deactivation_status = None
    site.deactivation_requested_by = None
    site.deactivation_requested_at = None
    site.deactivation_reason = None
    site.deactivation_approved_by = None
    site.deactivation_approved_at = None

    await db.commit()
    await db.refresh(site)
    return await enrich_site(db, site)


@router.delete("/{site_id}/allocations/{allocation_id}")
async def remove_site_allocation(site_id: UUID, allocation_id: UUID, end_date: Optional[date] = None,
                                 db: AsyncSession = Depends(get_db), token_data: dict = Depends(get_token_data)):
    """Resource-oriented alias using the allocation ID, preserving allocation rules."""
    from models.allocation import EmployeeSiteAllocation
    from routers.allocations import deallocate_guard
    org_id = UUID(token_data["org_id"])
    allocation = (await db.execute(select(EmployeeSiteAllocation).where(
        EmployeeSiteAllocation.id == allocation_id, EmployeeSiteAllocation.site_id == site_id,
        EmployeeSiteAllocation.org_id == org_id,
    ))).scalar_one_or_none()
    if not allocation:
        raise HTTPException(404, "Allocation not found")
    return await deallocate_guard(site_id, allocation.employee_id, end_date, db, token_data)
