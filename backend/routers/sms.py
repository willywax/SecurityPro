"""Bulk SMS (Beem): preview, campaigns, cancel, processing, provider balance.

Roles: admin/director/hr = any recipient; zone_manager = only active employees whose region is in one of
their zones (out-of-zone ids are dropped and counted; client ids and manual numbers are refused) and only
their own campaigns; every other role (site_manager included) gets 403. Phones and rendered texts are always
resolved here from the database, never accepted from the client.
"""
import hmac
import math
import os
from datetime import datetime, timezone, timedelta
from typing import Dict, List, Literal, Optional, Tuple
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, func, or_
from sqlalchemy.ext.asyncio import AsyncSession

from db.dependencies import get_db
from middleware.zone_scope import get_zone_ids_for_user
from models.client import Client
from models.employee import Employee
from models.enums import ACTIVE_EMPLOYMENT_STATUSES, AvailabilityStatus, ClientStatus, EmployeeType
from models.site import Site
from models.sms import SmsCampaign, SmsMessage, CAMPAIGN_STATUSES, MESSAGE_STATUSES
from models.zone import Region, Zone
from services.beem import BeemClient, BeemUnavailable, SmsNotConfigured, env_max_recipients, get_beem_client
from services.sms_settings import org_client, organization, configured_client, public_settings, encrypt
from utils.auth import get_token_data
from utils.sms import count_segments, dedupe_by_phone, normalize_phone, render, used_placeholders
from utils.sms_dispatch import dispatch_due, process_campaign

router = APIRouter(prefix="/sms", tags=["SMS"])

FULL_ROLES = {"admin", "director", "hr"}
SMS_ROLES = FULL_ROLES | {"zone_manager"}
MAX_SEGMENTS = 5
CONFIRM_ABOVE = 50
MAX_INPUT_IDS = 5000
MAX_ISSUES = 5000
LOCAL_TZ = ZoneInfo("Africa/Dar_es_Salaam")


# ------------------------------------------------------------------ schemas

class EmployeeFilter(BaseModel):
    employee_type: Optional[Literal["guard", "staff"]] = None
    zone_id: Optional[UUID] = None
    region_id: Optional[UUID] = None
    site_id: Optional[UUID] = None
    unallocated: bool = False


class Recipients(BaseModel):
    employee_ids: List[UUID] = Field(default_factory=list, max_length=MAX_INPUT_IDS)
    employee_filter: Optional[EmployeeFilter] = None
    client_ids: List[UUID] = Field(default_factory=list, max_length=MAX_INPUT_IDS)
    manual_numbers: List[str] = Field(default_factory=list, max_length=MAX_INPUT_IDS)


class SmsPreviewRequest(BaseModel):
    message: str = Field(max_length=2000)
    recipients: Recipients

    @field_validator("message")
    @classmethod
    def _message_not_empty(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("Message cannot be empty")
        return value.strip()


class SmsCampaignCreate(SmsPreviewRequest):
    name: Optional[str] = Field(default=None, max_length=200)
    scheduled_at: Optional[datetime] = None
    confirm: bool = False


# ------------------------------------------------------------------ helpers

def _auth(token_data: dict, roles=SMS_ROLES) -> Tuple[UUID, UUID, str]:
    role = token_data.get("role", "")
    if role not in roles:
        raise HTTPException(status_code=403, detail="Not authorized to use SMS")
    return UUID(token_data["org_id"]), UUID(token_data["sub"]), role


def _first_word(value: Optional[str]) -> str:
    return (value or "").strip().split(" ")[0] if value and value.strip() else ""


async def _resolve(payload: SmsPreviewRequest, org_id: UUID, user_id: UUID, role: str, db: AsyncSession) -> dict:
    """Resolve recipients into rendered messages plus the counts the preview reports. Writes nothing."""
    rec = payload.recipients
    allowed_zones = await get_zone_ids_for_user(user_id, role, org_id, db)
    if allowed_zones is not None and (rec.client_ids or rec.manual_numbers):
        raise HTTPException(status_code=403, detail="Zone managers can only message employees in their zones")

    counts = {"invalid": 0, "no_phone": 0, "duplicate": 0, "out_of_zone": 0, "not_found": 0}
    issues: List[dict] = []  # problem recipients the UI can list/download (never out-of-zone ones)

    def issue(reason: str, recipient_type: str, recipient_id, name, phone, duplicate_of=None) -> None:
        if len(issues) < MAX_ISSUES:
            issues.append({"reason": reason, "recipient_type": recipient_type,
                           "recipient_id": str(recipient_id) if recipient_id else None,
                           "name": name, "phone": phone, "duplicate_of": duplicate_of})
    active = Employee.employment_status.in_(ACTIVE_EMPLOYMENT_STATUSES)
    employees: Dict[UUID, Employee] = {}

    if rec.employee_ids:
        ids = set(rec.employee_ids)
        found = (await db.execute(select(Employee).where(
            Employee.org_id == org_id, Employee.id.in_(ids), active))).scalars().all()
        counts["not_found"] += len(ids) - len(found)
        for missing in sorted(ids - {e.id for e in found}, key=str):
            issue("not_found", "employee", missing, None, None)
        employees.update({e.id: e for e in found})

    if rec.employee_filter is not None:
        f = rec.employee_filter
        query = select(Employee).where(Employee.org_id == org_id, active)
        if f.employee_type:
            query = query.where(Employee.employee_type == EmployeeType(f.employee_type))
        if f.region_id:
            query = query.where(Employee.region_id == f.region_id)
        if f.zone_id:
            query = query.where(Employee.region_id.in_(
                select(Region.id).where(Region.zone_id == f.zone_id, Region.org_id == org_id)))
        if f.site_id:
            query = query.where(Employee.current_site_id == f.site_id)
        if f.unallocated:
            query = query.where(Employee.availability_status == AvailabilityStatus.AVAILABLE)
        for e in (await db.execute(query)).scalars().all():
            employees.setdefault(e.id, e)

    # Related names in batches (regions -> zones, current sites).
    region_ids = {e.region_id for e in employees.values() if e.region_id}
    regions = {r.id: r for r in (await db.execute(select(Region).where(
        Region.org_id == org_id, Region.id.in_(region_ids)))).scalars().all()} if region_ids else {}
    zone_ids = {r.zone_id for r in regions.values() if r.zone_id}
    zones = {z.id: z for z in (await db.execute(select(Zone).where(
        Zone.org_id == org_id, Zone.id.in_(zone_ids)))).scalars().all()} if zone_ids else {}
    site_ids = {e.current_site_id for e in employees.values() if e.current_site_id}
    sites = {s.id: s for s in (await db.execute(select(Site).where(
        Site.org_id == org_id, Site.id.in_(site_ids)))).scalars().all()} if site_ids else {}

    candidates = []  # (phone, recipient dict), in priority order employees > clients > manual

    def add(phones: List[Optional[str]], recipient: dict) -> None:
        present = [str(p).strip() for p in phones if p and str(p).strip()]
        if not present:
            counts["no_phone"] += 1
            issue("no_phone", recipient["recipient_type"], recipient["recipient_id"], recipient["name"], None)
            return
        normalised = next((n for n in (normalize_phone(p) for p in present) if n), None)
        if normalised is None:
            counts["invalid"] += 1
            issue("invalid", recipient["recipient_type"], recipient["recipient_id"], recipient["name"], " / ".join(present))
            return
        candidates.append((normalised, recipient))

    allowed_set = set(allowed_zones) if allowed_zones is not None else None
    for e in sorted(employees.values(), key=lambda x: (x.first_name or "", x.last_name or "", str(x.id))):
        region = regions.get(e.region_id)
        zone_id = region.zone_id if region else None
        if allowed_set is not None and zone_id not in allowed_set:
            counts["out_of_zone"] += 1
            continue
        zone = zones.get(zone_id)
        site = sites.get(e.current_site_id)
        add([e.phone_1, e.phone_2], {
            "recipient_type": "employee", "recipient_id": e.id,
            "name": " ".join(p for p in (e.first_name, e.last_name) if p),
            "context": {"first_name": e.first_name, "guard_no": e.guard_no,
                        "site_name": site.site_name if site else "", "zone_name": zone.zone_name if zone else ""},
        })

    if rec.client_ids:
        ids = set(rec.client_ids)
        clients = (await db.execute(select(Client).where(
            Client.org_id == org_id, Client.id.in_(ids), Client.status == ClientStatus.ACTIVE))).scalars().all()
        counts["not_found"] += len(ids) - len(clients)
        for missing in sorted(ids - {c.id for c in clients}, key=str):
            issue("not_found", "client", missing, None, None)
        for c in sorted(clients, key=lambda x: (x.client_name or "", str(x.id))):
            add([c.phone_1, c.phone_2], {
                "recipient_type": "client", "recipient_id": c.id, "name": c.client_name,
                "context": {"first_name": _first_word(c.contact_person) or c.client_name},
            })

    for raw in rec.manual_numbers:
        add([raw], {"recipient_type": "manual", "recipient_id": None, "name": None, "context": {}})

    kept, counts["duplicate"] = dedupe_by_phone(candidates)
    if counts["duplicate"]:
        first = {}
        for phone, r in candidates:
            if phone not in first:
                first[phone] = r
            elif first[phone] is not r:
                kept_r = first[phone]
                issue("duplicate", r["recipient_type"], r["recipient_id"], r["name"], phone,
                      duplicate_of=kept_r["name"] or phone)
    messages = []
    for phone, r in kept:
        text = render(payload.message, r["context"])
        info = count_segments(text)
        messages.append({**r, "phone": phone, "text": text, "segments": info.segments, "is_unicode": info.is_unicode})
    return {"messages": messages, "counts": counts, "issues": issues}


def _summary(resolved: dict, message: str) -> dict:
    messages = resolved["messages"]
    segs = [m["segments"] for m in messages]
    valid = len(messages)
    max_recipients = env_max_recipients()
    return {
        "valid_count": valid,
        "invalid_count": resolved["counts"]["invalid"],
        "duplicate_count": resolved["counts"]["duplicate"],
        "no_phone_count": resolved["counts"]["no_phone"],
        "out_of_zone_count": resolved["counts"]["out_of_zone"],
        "not_found_count": resolved["counts"]["not_found"],
        "is_unicode": any(m["is_unicode"] for m in messages) or count_segments(message).is_unicode,
        "max_segments": max(segs, default=count_segments(message).segments),
        "total_segments": sum(segs),
        "over_segment_limit_count": sum(1 for s in segs if s > MAX_SEGMENTS),
        "placeholders_used": used_placeholders(message),
        "distinct_texts": len({m["text"] for m in messages}),
        "requires_confirm": valid > CONFIRM_ABOVE,
        "max_recipients": max_recipients,
        "over_recipient_limit": valid > max_recipients,
        "samples": [{"name": m["name"], "recipient_type": m["recipient_type"], "text": m["text"]} for m in messages[:3]],
        "issues": resolved["issues"],
        "issues_truncated": len(resolved["issues"]) >= MAX_ISSUES,
    }


async def _status_counts(db: AsyncSession, org_id: UUID, campaign_ids: List[UUID]) -> Dict[UUID, Dict[str, int]]:
    out: Dict[UUID, Dict[str, int]] = {cid: {s: 0 for s in MESSAGE_STATUSES} for cid in campaign_ids}
    if not campaign_ids:
        return out
    rows = (await db.execute(
        select(SmsMessage.campaign_id, SmsMessage.status, func.count())
        .where(SmsMessage.org_id == org_id, SmsMessage.campaign_id.in_(campaign_ids))
        .group_by(SmsMessage.campaign_id, SmsMessage.status)
    )).all()
    for cid, st, n in rows:
        out.setdefault(cid, {})[st] = n
    return out


def _campaign_out(c: SmsCampaign, counts: Dict[str, int]) -> dict:
    return {
        "id": str(c.id), "name": c.name, "message": c.message, "status": c.status,
        "recipient_count": c.recipient_count, "segments": c.segments,
        "scheduled_at": c.scheduled_at, "sent_at": c.sent_at, "created_at": c.created_at,
        "created_by": str(c.created_by) if c.created_by else None,
        "cancelled_at": c.cancelled_at, "provider_invalid_count": c.provider_invalid_count,
        "status_counts": counts,
    }


async def _get_campaign(db: AsyncSession, campaign_id: UUID, org_id: UUID, user_id: UUID, role: str,
                        for_update: bool = False) -> SmsCampaign:
    query = select(SmsCampaign).where(SmsCampaign.id == campaign_id, SmsCampaign.org_id == org_id)
    if role not in FULL_ROLES:
        query = query.where(SmsCampaign.created_by == user_id)
    if for_update:
        query = query.with_for_update()
    campaign = (await db.execute(query)).scalar_one_or_none()
    if campaign is None:
        raise HTTPException(status_code=404, detail="SMS campaign not found")
    return campaign


def _scheduled_utc(value: Optional[datetime]) -> Optional[datetime]:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=LOCAL_TZ)  # naive times are Tanzanian local time
    value = value.astimezone(timezone.utc)
    if value <= datetime.now(timezone.utc) + timedelta(minutes=1):
        raise HTTPException(status_code=400, detail="Scheduled time must be in the future")
    return value


# ------------------------------------------------------------------ endpoints (static paths first)

class SmsSettingsUpdate(BaseModel):
    enabled: bool
    dry_run: bool = False
    sender_id: str = Field(max_length=50)
    api_key: Optional[str] = Field(default=None, max_length=1000)
    secret_key: Optional[str] = Field(default=None, max_length=1000)


@router.get("/settings")
async def sms_settings(db: AsyncSession = Depends(get_db), client: BeemClient = Depends(get_beem_client),
                       token_data: dict = Depends(get_token_data)):
    org_id, _, _ = _auth(token_data)
    client = await org_client(db, org_id, client)
    return {**public_settings(client), "max_recipients": env_max_recipients(),
            "confirm_above": CONFIRM_ABOVE, "max_segments": MAX_SEGMENTS}


@router.put("/settings")
async def update_sms_settings(payload: SmsSettingsUpdate, db: AsyncSession = Depends(get_db),
                              client: BeemClient = Depends(get_beem_client),
                              token_data: dict = Depends(get_token_data)):
    org_id, _, _ = _auth(token_data, {"admin", "director"})
    org = await organization(db, org_id, lock=True)
    settings = dict(org.sms_settings or {})
    # Preserve existing environment credentials on the first save, then use only tenant settings.
    for field, fallback in (("api_key", client._api_key), ("secret_key", client._secret_key)):
        value = getattr(payload, field)
        if value and value.strip():
            settings[field] = encrypt(value.strip())
        elif org.sms_settings is None and fallback:
            settings[field] = encrypt(fallback)
    settings.update(enabled=payload.enabled, dry_run=payload.dry_run, sender_id=payload.sender_id.strip())
    effective = configured_client(settings, client)
    if payload.enabled and not (effective._api_key and effective._secret_key and effective.sender_id):
        raise HTTPException(400, "API key, secret key and sender ID are required to enable SMS")
    org.sms_settings = settings
    await db.commit()
    return public_settings(effective)


@router.post("/preview")
async def preview_sms(payload: SmsPreviewRequest, db: AsyncSession = Depends(get_db),
                      client: BeemClient = Depends(get_beem_client),
                      token_data: dict = Depends(get_token_data)):
    org_id, user_id, role = _auth(token_data)
    client = await org_client(db, org_id, client)
    resolved = await _resolve(payload, org_id, user_id, role, db)
    return {**_summary(resolved, payload.message), "dry_run": client.dry_run}


@router.get("/balance")
async def sms_balance(db: AsyncSession = Depends(get_db), client: BeemClient = Depends(get_beem_client), token_data: dict = Depends(get_token_data)):
    org_id, _, _ = _auth(token_data, FULL_ROLES)
    client = await org_client(db, org_id, client)
    try:
        return await client.get_balance()
    except SmsNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except BeemUnavailable as exc:
        raise HTTPException(status_code=502, detail=f"Could not read the SMS balance: {exc}")


@router.post("/dispatch")
async def dispatch_sms(x_dispatch_token: Optional[str] = Header(default=None),
                       db: AsyncSession = Depends(get_db), client: BeemClient = Depends(get_beem_client)):
    """Called by Cloud Scheduler with header X-Dispatch-Token = SMS_DISPATCH_TOKEN. Not a user endpoint."""
    expected = os.environ.get("SMS_DISPATCH_TOKEN", "")
    if not expected:
        raise HTTPException(status_code=503, detail="SMS dispatch is not configured")
    if not x_dispatch_token or not hmac.compare_digest(x_dispatch_token, expected):
        raise HTTPException(status_code=401, detail="Invalid dispatch token")
    return await dispatch_due(db, client)


@router.post("/campaigns", status_code=status.HTTP_201_CREATED)
async def create_campaign(payload: SmsCampaignCreate, db: AsyncSession = Depends(get_db),
                          client: BeemClient = Depends(get_beem_client),
                          token_data: dict = Depends(get_token_data)):
    org_id, user_id, role = _auth(token_data)
    client = await org_client(db, org_id, client)
    if not client.enabled:
        raise HTTPException(409, "SMS sending is disabled in Settings")
    scheduled_at = _scheduled_utc(payload.scheduled_at)
    if not client.configured:
        raise HTTPException(status_code=503, detail="SMS is not configured")

    resolved = await _resolve(payload, org_id, user_id, role, db)
    summary = _summary(resolved, payload.message)
    messages = resolved["messages"]
    if not messages:
        raise HTTPException(status_code=400, detail="No valid recipients")
    if summary["over_recipient_limit"]:
        raise HTTPException(status_code=400, detail=f"Too many recipients ({len(messages)}); the limit is {summary['max_recipients']}")
    if summary["max_segments"] > MAX_SEGMENTS:
        raise HTTPException(status_code=400, detail=f"Message is too long ({summary['max_segments']} SMS parts); the limit is {MAX_SEGMENTS}")
    if summary["requires_confirm"] and not payload.confirm:
        raise HTTPException(status_code=400, detail=f"Sending to more than {CONFIRM_ABOVE} recipients needs confirm=true")

    name = (payload.name or "").strip() or f"SMS {datetime.now(LOCAL_TZ):%Y-%m-%d %H:%M}"
    campaign = SmsCampaign(
        org_id=org_id, created_by=user_id, name=name, message=payload.message, status="queued",
        recipient_count=len(messages), segments=summary["total_segments"], scheduled_at=scheduled_at,
    )
    db.add(campaign)
    await db.flush()
    db.add_all([SmsMessage(
        org_id=org_id, created_by=user_id, campaign_id=campaign.id, recipient_type=m["recipient_type"],
        recipient_id=m["recipient_id"], name=m["name"], phone=m["phone"], rendered_text=m["text"],
        segments=m["segments"], status="pending",
    ) for m in messages])
    await db.commit()

    if scheduled_at is None:
        campaign = await process_campaign(db, campaign.id, org_id, client) or campaign
    counts = await _status_counts(db, org_id, [campaign.id])
    return {**_campaign_out(campaign, counts[campaign.id]), "preview": {k: v for k, v in summary.items() if k not in ("samples", "issues")},
            "dry_run": client.dry_run}


@router.get("/campaigns")
async def list_campaigns(
    status_filter: Optional[str] = Query(None, alias="status"),
    search: Optional[str] = None,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    org_id, user_id, role = _auth(token_data)
    query = select(SmsCampaign).where(SmsCampaign.org_id == org_id)
    if role not in FULL_ROLES:
        query = query.where(SmsCampaign.created_by == user_id)
    if status_filter:
        if status_filter not in CAMPAIGN_STATUSES:
            raise HTTPException(status_code=400, detail=f"status must be one of {', '.join(CAMPAIGN_STATUSES)}")
        query = query.where(SmsCampaign.status == status_filter)
    if search:
        query = query.where(or_(SmsCampaign.name.ilike(f"%{search}%"), SmsCampaign.message.ilike(f"%{search}%")))
    if date_from:
        query = query.where(SmsCampaign.created_at >= date_from)
    if date_to:
        query = query.where(SmsCampaign.created_at <= date_to)
    total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar_one()
    rows = (await db.execute(query.order_by(SmsCampaign.created_at.desc())
                             .offset((page - 1) * page_size).limit(page_size))).scalars().all()
    counts = await _status_counts(db, org_id, [c.id for c in rows])
    return {
        "campaigns": [_campaign_out(c, counts[c.id]) for c in rows],
        "total": total, "page": page, "page_size": page_size,
        "total_pages": math.ceil(total / page_size) if total else 0,
    }


@router.get("/campaigns/{campaign_id}")
async def get_campaign(
    campaign_id: UUID,
    status_filter: Optional[str] = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    org_id, user_id, role = _auth(token_data)
    campaign = await _get_campaign(db, campaign_id, org_id, user_id, role)
    query = select(SmsMessage).where(SmsMessage.org_id == org_id, SmsMessage.campaign_id == campaign.id)
    if status_filter:
        if status_filter not in MESSAGE_STATUSES:
            raise HTTPException(status_code=400, detail=f"status must be one of {', '.join(MESSAGE_STATUSES)}")
        query = query.where(SmsMessage.status == status_filter)
    total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar_one()
    rows = (await db.execute(query.order_by(SmsMessage.name.nulls_last(), SmsMessage.phone)
                             .offset((page - 1) * page_size).limit(page_size))).scalars().all()
    counts = await _status_counts(db, org_id, [campaign.id])
    return {
        "campaign": _campaign_out(campaign, counts[campaign.id]),
        "messages": [{
            "id": str(m.id), "recipient_type": m.recipient_type,
            "recipient_id": str(m.recipient_id) if m.recipient_id else None, "name": m.name, "phone": m.phone,
            "rendered_text": m.rendered_text, "segments": m.segments, "status": m.status,
            "provider_message_id": m.provider_message_id, "error": m.error, "sent_at": m.sent_at,
        } for m in rows],
        "total": total, "page": page, "page_size": page_size,
        "total_pages": math.ceil(total / page_size) if total else 0,
    }


@router.post("/campaigns/{campaign_id}/cancel")
async def cancel_campaign(campaign_id: UUID, db: AsyncSession = Depends(get_db),
                          token_data: dict = Depends(get_token_data)):
    org_id, user_id, role = _auth(token_data)
    campaign = await _get_campaign(db, campaign_id, org_id, user_id, role, for_update=True)
    attempted = (await db.execute(select(func.count()).where(
        SmsMessage.org_id == org_id, SmsMessage.campaign_id == campaign.id,
        SmsMessage.attempted_at.is_not(None)))).scalar_one()
    if campaign.status not in ("draft", "queued") or attempted:
        raise HTTPException(status_code=409, detail="Only campaigns that have not started sending can be cancelled")
    campaign.status = "cancelled"
    campaign.cancelled_at = datetime.now(timezone.utc)
    campaign.cancelled_by = user_id
    await db.commit()
    counts = await _status_counts(db, org_id, [campaign.id])
    return _campaign_out(campaign, counts[campaign.id])


@router.post("/campaigns/{campaign_id}/process")
async def process_campaign_now(campaign_id: UUID, db: AsyncSession = Depends(get_db),
                               client: BeemClient = Depends(get_beem_client),
                               token_data: dict = Depends(get_token_data)):
    """Continue sending a campaign that is still in progress (or a scheduled one that is now due)."""
    org_id, user_id, role = _auth(token_data)
    campaign = await _get_campaign(db, campaign_id, org_id, user_id, role)
    client = await org_client(db, org_id, client)
    if not client.enabled:
        raise HTTPException(409, "SMS sending is disabled in Settings")
    if campaign.scheduled_at and campaign.scheduled_at > datetime.now(timezone.utc):
        raise HTTPException(status_code=409, detail="This campaign is scheduled for later")
    if not client.configured:
        raise HTTPException(status_code=503, detail="SMS is not configured")
    await db.commit()  # end the read transaction before the claim locks
    campaign = await process_campaign(db, campaign.id, org_id, client) or campaign
    counts = await _status_counts(db, org_id, [campaign.id])
    return _campaign_out(campaign, counts[campaign.id])
