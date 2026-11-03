"""Create and view events within the caller's site or zone scope."""
from datetime import date, datetime
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy import select, func
from db.dependencies import get_db
from utils.auth import get_token_data
from middleware.site_scope import get_site_ids_for_user, require_site_access
from middleware.zone_scope import get_zone_ids_for_user
from models.event import Event
from models.site import Site
from models.zone import Region

router = APIRouter(prefix="/events", tags=["Events"])


class EventCreate(BaseModel):
    site_id: UUID
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=10000)
    event_date: date


class EventResponse(EventCreate):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    status: str
    created_at: datetime


async def scoped_query(db, token):
    org, user = UUID(token["org_id"]), UUID(token["sub"])
    role = token.get("role")
    q = select(Event).where(Event.org_id == org)
    sites = await get_site_ids_for_user(user, role, org, db)
    if sites is not None:
        q = q.where(Event.site_id.in_(sites))
    zones = await get_zone_ids_for_user(user, role, org, db)
    if zones is not None:
        q = q.where(Event.site_id.in_(select(Site.id).join(Region, Region.id == Site.region_id).where(
            Site.org_id == org, Region.org_id == org, Region.zone_id.in_(zones))))
    return q


@router.get("")
async def list_events(site_id: UUID | None = None, page: int = Query(1, ge=1),
                      page_size: int = Query(25, ge=1, le=100), db=Depends(get_db), token=Depends(get_token_data)):
    q = await scoped_query(db, token)
    if site_id:
        q = q.where(Event.site_id == site_id)
    total = (await db.execute(select(func.count()).select_from(q.subquery()))).scalar_one()
    rows = (await db.execute(q.order_by(Event.event_date.desc(), Event.id).offset((page - 1) * page_size).limit(page_size))).scalars().all()
    return {"events": [EventResponse.model_validate(x) for x in rows], "total": total,
            "page": page, "total_pages": (total + page_size - 1) // page_size}


@router.post("", response_model=EventResponse, status_code=201)
async def create_event(body: EventCreate, db=Depends(get_db), token=Depends(get_token_data)):
    org, user, role = UUID(token["org_id"]), UUID(token["sub"]), token.get("role")
    if role not in {"admin", "director", "hr", "zone_manager", "site_manager"}:
        raise HTTPException(403, "Not authorized to create events")
    await require_site_access(body.site_id, user, role, org, db)
    site = (await db.execute(select(Site).where(Site.id == body.site_id, Site.org_id == org))).scalar_one_or_none()
    if not site:
        raise HTTPException(404, "Site not found")
    zones = await get_zone_ids_for_user(user, role, org, db)
    if zones is not None:
        region = (await db.execute(select(Region).where(Region.id == site.region_id, Region.org_id == org))).scalar_one_or_none()
        if region is None or region.zone_id not in zones:
            raise HTTPException(403, "Not authorized for this site")
    event = Event(org_id=org, created_by=user, **body.model_dump())
    db.add(event)
    await db.commit()
    await db.refresh(event)
    return event


@router.get("/{event_id}", response_model=EventResponse)
async def get_event(event_id: UUID, db=Depends(get_db), token=Depends(get_token_data)):
    event = (await db.execute((await scoped_query(db, token)).where(Event.id == event_id))).scalar_one_or_none()
    if not event:
        raise HTTPException(404, "Event not found")
    return event
