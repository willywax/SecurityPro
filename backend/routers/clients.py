from middleware.site_scope import get_site_ids_for_user
# Client Router - CRUD operations for Client management module - Migrated to SQLAlchemy

from fastapi import APIRouter, HTTPException, status, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from pydantic import BaseModel, EmailStr
from typing import Optional, List
from datetime import datetime
from uuid import UUID
import uuid

from db.dependencies import get_db
from models.client import Client
from models.enums import ClientStatus
from utils.auth import get_token_data

router = APIRouter(prefix="/clients", tags=["Clients"])


# ============ SCHEMAS ============

class ClientCreate(BaseModel):
    client_name: str
    contact_person: str
    phone_1: str
    phone_2: Optional[str] = None
    email: Optional[EmailStr] = None
    billing_email: Optional[EmailStr] = None
    address: str
    status: ClientStatus = ClientStatus.ACTIVE
    notes: Optional[str] = None


class ClientUpdate(BaseModel):
    client_name: Optional[str] = None
    contact_person: Optional[str] = None
    phone_1: Optional[str] = None
    phone_2: Optional[str] = None
    email: Optional[EmailStr] = None
    billing_email: Optional[EmailStr] = None
    address: Optional[str] = None
    status: Optional[ClientStatus] = None
    notes: Optional[str] = None


class ClientResponse(BaseModel):
    id: UUID
    org_id: UUID
    client_id: str
    client_name: str
    contact_person: Optional[str] = None
    phone_1: Optional[str] = None
    phone_2: Optional[str] = None
    email: Optional[str] = None
    billing_email: Optional[str] = None
    address: Optional[str] = None
    status: ClientStatus
    notes: Optional[str] = None
    created_at: datetime
    updated_at: Optional[datetime] = None
    created_by: Optional[UUID] = None

    class Config:
        from_attributes = True


class ClientListResponse(BaseModel):
    clients: List[ClientResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class ClientSiteItem(BaseModel):
    id: UUID
    site_id: str
    site_name: str
    region_name: Optional[str] = None
    zone_name: Optional[str] = None
    status: str
    contact_person: Optional[str] = None
    contact_phone: Optional[str] = None

    class Config:
        from_attributes = True


class ClientSitesSummary(BaseModel):
    total_sites: int
    active_sites: int
    inactive_sites: int


class ClientSitesResponse(BaseModel):
    sites: List[ClientSiteItem]
    summary: ClientSitesSummary


class MessageResponse(BaseModel):
    message: str


# ============ HELPERS ============

async def generate_client_id(db: AsyncSession, org_id: UUID) -> str:
    """Generate auto-incrementing client ID like CLT0001"""
    result = await db.execute(
        select(Client.client_id)
        .where(Client.org_id == org_id)
        .where(Client.client_id.like("CLT%"))
        .order_by(Client.client_id.desc())
        .limit(1)
    )
    last_id = result.scalar_one_or_none()

    if last_id:
        try:
            num = int(last_id.replace("CLT", ""))
            return f"CLT{str(num + 1).zfill(4)}"
        except ValueError:
            return "CLT0001"
    return "CLT0001"


# ============ CRUD ENDPOINTS ============

@router.post("", response_model=ClientResponse, status_code=status.HTTP_201_CREATED)
async def create_client(
    client: ClientCreate,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data)
):
    """Create a new client"""
    org_id = UUID(token_data.get("org_id"))
    user_id = UUID(token_data.get("sub"))

    # Generate client ID
    client_id = await generate_client_id(db, org_id)

    # Create client
    new_client = Client(
        org_id=org_id,
        client_id=client_id,
        created_by=user_id,
        **client.model_dump()
    )

    db.add(new_client)
    await db.commit()
    await db.refresh(new_client)

    return new_client


@router.get("", response_model=ClientListResponse)
async def get_clients(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    search: Optional[str] = None,
    status_filter: Optional[ClientStatus] = None,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data)
):
    """Get all clients with pagination and filters"""
    from middleware.zone_scope import get_zone_ids_for_user
    from models.site import Site
    from models.zone import Region

    org_id = UUID(token_data.get("org_id"))
    user_id = UUID(token_data.get("sub"))
    role = token_data.get("role", "")

    # Base query
    query = select(Client).where(Client.org_id == org_id)
    site_ids = await get_site_ids_for_user(user_id, role, org_id, db)
    if site_ids is not None:
        query = query.where(Client.id.in_(select(Site.client_id).where(Site.org_id == org_id, Site.id.in_(site_ids))))

    # Zone-based data scoping — clients with at least one site in the user's zones
    allowed_zone_ids = await get_zone_ids_for_user(user_id, role, org_id, db)
    if allowed_zone_ids is not None:
        scoped_region_ids = select(Region.id).where(
            Region.zone_id.in_(allowed_zone_ids), Region.org_id == org_id
        )
        scoped_client_ids = (
            select(Site.client_id)
            .where(Site.region_id.in_(scoped_region_ids), Site.org_id == org_id)
            .distinct()
        )
        query = query.where(Client.id.in_(scoped_client_ids))

    # Apply filters
    if search:
        query = query.where(
            (Client.client_name.ilike(f"%{search}%")) |
            (Client.client_id.ilike(f"%{search}%"))
        )
    if status_filter:
        query = query.where(Client.status == status_filter)

    # Count total
    count_query = select(func.count()).select_from(query.subquery())
    total_result = await db.execute(count_query)
    total = total_result.scalar()

    # Paginate
    query = query.order_by(Client.created_at.desc())
    query = query.offset((page - 1) * page_size).limit(page_size)

    result = await db.execute(query)
    clients = result.scalars().all()

    return ClientListResponse(
        clients=clients,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=(total + page_size - 1) // page_size
    )


@router.get("/{client_id}/sites", response_model=ClientSitesResponse)
async def get_client_sites(
    client_id: UUID,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    """Return all sites for a client with region/zone enrichment and summary counts."""
    from models.site import Site
    from models.zone import Region, Zone

    org_id = UUID(token_data.get("org_id"))

    client_result = await db.execute(
        select(Client).where(Client.id == client_id, Client.org_id == org_id)
    )
    if not client_result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Client not found")

    site_ids = await get_site_ids_for_user(UUID(token_data["sub"]), token_data.get("role"), org_id, db)
    result = await db.execute(
        select(Site)
        .where(Site.client_id == client_id, Site.org_id == org_id)
        .where(Site.id.in_(site_ids) if site_ids is not None else True)
        .order_by(Site.site_name)
    )
    sites = result.scalars().all()

    region_ids = {s.region_id for s in sites if s.region_id}
    regions_by_id: dict = {}
    zones_by_id: dict = {}

    if region_ids:
        regions = (await db.execute(select(Region).where(Region.id.in_(region_ids)))).scalars().all()
        regions_by_id = {r.id: r for r in regions}
        zone_ids = {r.zone_id for r in regions if r.zone_id}
        if zone_ids:
            zones = (await db.execute(select(Zone).where(Zone.id.in_(zone_ids)))).scalars().all()
            zones_by_id = {z.id: z for z in zones}

    enriched = []
    for site in sites:
        region = regions_by_id.get(site.region_id)
        zone = zones_by_id.get(region.zone_id) if region else None
        enriched.append(ClientSiteItem(
            id=site.id,
            site_id=site.site_id,
            site_name=site.site_name,
            region_name=region.region_name if region else None,
            zone_name=zone.zone_name if zone else None,
            status=site.status.value,
            contact_person=site.contact_person,
            contact_phone=site.contact_phone,
        ))

    active_count = sum(1 for s in sites if s.status.value == "active")
    inactive_count = sum(1 for s in sites if s.status.value != "active")

    return ClientSitesResponse(
        sites=enriched,
        summary=ClientSitesSummary(
            total_sites=len(sites),
            active_sites=active_count,
            inactive_sites=inactive_count,
        ),
    )


@router.get("/{client_id}", response_model=ClientResponse)
async def get_client(
    client_id: UUID,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data)
):
    """Get a single client by ID"""
    org_id = UUID(token_data.get("org_id"))

    result = await db.execute(
        select(Client).where(Client.id == client_id, Client.org_id == org_id)
    )
    client = result.scalar_one_or_none()

    if not client:
        raise HTTPException(status_code=404, detail="Client not found")

    return client


@router.put("/{client_id}", response_model=ClientResponse)
async def update_client(
    client_id: UUID,
    client_update: ClientUpdate,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data)
):
    """Update a client"""
    org_id = UUID(token_data.get("org_id"))

    result = await db.execute(
        select(Client).where(Client.id == client_id, Client.org_id == org_id)
    )
    client = result.scalar_one_or_none()

    if not client:
        raise HTTPException(status_code=404, detail="Client not found")

    # Update fields
    update_data = client_update.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(client, field, value)

    await db.commit()
    await db.refresh(client)

    return client


@router.delete("/{client_id}", response_model=MessageResponse)
async def delete_client(
    client_id: UUID,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data)
):
    """Delete a client"""
    org_id = UUID(token_data.get("org_id"))

    result = await db.execute(
        select(Client).where(Client.id == client_id, Client.org_id == org_id)
    )
    client = result.scalar_one_or_none()

    if not client:
        raise HTTPException(status_code=404, detail="Client not found")

    await db.delete(client)
    await db.commit()

    return MessageResponse(message="Client deleted successfully")
