from middleware.site_scope import get_site_ids_for_user, require_site_access
from models.enums import ACTIVE_EMPLOYMENT_STATUSES
"""Two-shift daily log API."""
from datetime import date, datetime, timedelta, timezone
from typing import List, Optional
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, field_validator
from sqlalchemy import select, func, true
from sqlalchemy.ext.asyncio import AsyncSession
from db.dependencies import get_db
from middleware.zone_scope import get_zone_ids_for_user
from models.allocation import EmployeeSiteAllocation
from models.daily_log import DailyLog, DailyLogAttendance, DailyLogIncident
from models.employee import Employee
from models.site import Site
from models.zone import Region, Zone
from utils.auth import get_token_data

router = APIRouter(prefix="/daily-logs", tags=["Daily Logs"])
STATUSES = {"present", "absent", "late", "left_early", "na"}

class AttendanceInput(BaseModel):
    employee_id: UUID
    shift_assignment: str = "both"
    morning_status: str = "present"
    evening_status: str = "present"
    morning_notes: Optional[str] = None
    evening_notes: Optional[str] = None

    @field_validator("shift_assignment")
    @classmethod
    def assignment_valid(cls, v):
        if v not in {"morning", "evening", "both"}: raise ValueError("Invalid shift assignment")
        return v

    @field_validator("morning_status", "evening_status")
    @classmethod
    def status_valid(cls, v):
        if v not in STATUSES: raise ValueError("Invalid attendance status")
        return v

class IncidentInput(BaseModel):
    incident_type: str
    description: str
    severity: str = "low"
    reported_by: Optional[str] = None

class DailyLogCreate(BaseModel):
    site_id: UUID
    log_date: date
    overall_status: str = "normal"
    notes: Optional[str] = None
    shift_being_submitted: str
    attendance: List[AttendanceInput] = []
    incidents: List[IncidentInput] = []

    @field_validator("shift_being_submitted")
    @classmethod
    def shift_valid(cls, v):
        if v not in {"morning", "evening"}: raise ValueError("Shift must be morning or evening")
        return v

class ShiftSummary(BaseModel):
    present: int = 0; absent: int = 0; late: int = 0; left_early: int = 0; na: int = 0; total: int = 0

class AttendanceResponse(BaseModel):
    id: UUID; employee_id: Optional[UUID] = None; employee_name: str; guard_no: Optional[str] = None
    shift_assignment: str; morning_status: str; evening_status: str
    morning_notes: Optional[str] = None; evening_notes: Optional[str] = None

class IncidentResponse(BaseModel):
    id: UUID; incident_type: str; description: str; severity: str; reported_by: Optional[str] = None

class DailyLogSummary(BaseModel):
    id: UUID; site_id: UUID; site_name: Optional[str] = None; zone_id: Optional[UUID] = None; zone_name: Optional[str] = None
    log_date: date; submission_time: datetime; overall_status: str; log_status: str
    morning_submitted: bool; evening_submitted: bool; submitted_by_name: Optional[str] = None
    present_count: int = 0; total_guards: int = 0; incident_count: int = 0

class DailyLogDetail(DailyLogSummary):
    notes: Optional[str] = None; morning_submitted_at: Optional[datetime] = None; evening_submitted_at: Optional[datetime] = None
    attendance: List[AttendanceResponse] = []; incidents: List[IncidentResponse] = []
    morning_summary: ShiftSummary; evening_summary: ShiftSummary; message: Optional[str] = None

async def zone_for_site(db, site):
    if not site.region_id: return None
    region = (await db.execute(select(Region).where(Region.id == site.region_id))).scalar_one_or_none()
    return region.zone_id if region else None

async def authorize_site(db, site_id, org_id, user_id, role):
    await require_site_access(site_id, user_id, role, org_id, db)
    site = (await db.execute(select(Site).where(Site.id == site_id, Site.org_id == org_id))).scalar_one_or_none()
    if not site: raise HTTPException(404, "Site not found")
    if site.status == "inactive": raise HTTPException(400, "Cannot submit logs for inactive site")
    zone_id = await zone_for_site(db, site)
    allowed = await get_zone_ids_for_user(user_id, role, org_id, db)
    if allowed is not None and (zone_id is None or zone_id not in allowed): raise HTTPException(403, "Not authorized for this site")
    return site, zone_id

def summary(rows, shift):
    values = [getattr(x, f"{shift}_status") for x in rows]
    return {**{x: values.count(x) for x in STATUSES}, "total": len(values)}

def calc_status(log):
    return "complete" if log.morning_submitted and log.evening_submitted else "morning_only" if log.morning_submitted else "evening_only" if log.evening_submitted else "incomplete"

async def maps_for(db, logs):
    from models.auth import User
    sids, zids, uids = {x.site_id for x in logs}, {x.zone_id for x in logs if x.zone_id}, {x.submitted_by for x in logs if x.submitted_by}
    sites = (await db.execute(select(Site).where(Site.id.in_(sids)))).scalars().all() if sids else []
    zones = (await db.execute(select(Zone).where(Zone.id.in_(zids)))).scalars().all() if zids else []
    users = (await db.execute(select(User).where(User.id.in_(uids)))).scalars().all() if uids else []
    return {x.id:x for x in sites}, {x.id:x for x in zones}, {x.id:f"{x.first_name} {x.last_name}".strip() for x in users}

async def build_detail(log, db, message=None, site_manager=False):
    rows = (await db.execute(select(DailyLogAttendance).where(DailyLogAttendance.log_id == log.id))).scalars().all()
    if site_manager:
        current_ids = set((await db.execute(select(Employee.id).where(
            Employee.org_id == log.org_id, Employee.current_site_id == log.site_id,
            Employee.employment_status.in_(ACTIVE_EMPLOYMENT_STATUSES),
        ))).scalars().all())
        from services.leave_service import cover_query
        from models.leave import LeaveReliever, LeaveRequest
        cover_ids = (await db.execute(cover_query(log.org_id, log.log_date, log.log_date).where(
            LeaveReliever.site_id == log.site_id, LeaveRequest.status.in_(("approved", "completed")),
        ))).scalars().all()
        current_ids.update((await db.execute(select(Employee.id).where(
            Employee.org_id == log.org_id, Employee.id.in_([c.reliever_employee_id for c in cover_ids]),
            Employee.employment_status.in_(ACTIVE_EMPLOYMENT_STATUSES),
        ))).scalars().all())
        rows = [row for row in rows if row.employee_id in current_ids]
    incidents = (await db.execute(select(DailyLogIncident).where(DailyLogIncident.log_id == log.id))).scalars().all()
    sites, zones, users = await maps_for(db, [log]); ms, es = summary(rows,"morning"), summary(rows,"evening")
    return {"id":log.id,"site_id":log.site_id,"site_name":getattr(sites.get(log.site_id),"site_name",None),"zone_id":log.zone_id,
      "zone_name":getattr(zones.get(log.zone_id),"zone_name",None),"log_date":log.log_date,"submission_time":log.submission_time,
      "overall_status":log.overall_status,"notes":log.notes,"log_status":log.log_status,"morning_submitted":log.morning_submitted,
      "evening_submitted":log.evening_submitted,"morning_submitted_at":log.morning_submitted_at,"evening_submitted_at":log.evening_submitted_at,
      "submitted_by_name":users.get(log.submitted_by),"present_count":ms["present"]+es["present"],"total_guards":len(rows),"incident_count":len(incidents),
      "attendance":[{"id":x.id,"employee_id":x.employee_id,"employee_name":x.employee_name,"guard_no":x.guard_no,"shift_assignment":x.shift_assignment,
        "morning_status":x.morning_status,"evening_status":x.evening_status,"morning_notes":x.morning_notes,"evening_notes":x.evening_notes} for x in rows],
      "incidents":[{"id":x.id,"incident_type":x.incident_type,"description":x.description,"severity":x.severity,"reported_by":x.reported_by} for x in incidents],
      "morning_summary":ms,"evening_summary":es,"message":message}

@router.get("/check", response_model=Optional[DailyLogDetail])
async def check_log(site_id:UUID, log_date:date, db:AsyncSession=Depends(get_db), token_data:dict=Depends(get_token_data)):
    org,user,role=UUID(token_data["org_id"]),UUID(token_data["sub"]),token_data.get("role","")
    await authorize_site(db,site_id,org,user,role)
    log=(await db.execute(select(DailyLog).where(DailyLog.org_id==org,DailyLog.site_id==site_id,DailyLog.log_date==log_date))).scalar_one_or_none()
    return await build_detail(log,db,site_manager=role == "site_manager") if log else None

@router.post("", response_model=DailyLogDetail, status_code=201)
async def submit_log(body:DailyLogCreate, db:AsyncSession=Depends(get_db), token_data:dict=Depends(get_token_data)):
    org,user,role=UUID(token_data["org_id"]),UUID(token_data["sub"]),token_data.get("role","")
    _,zone=await authorize_site(db,body.site_id,org,user,role)
    from services.leave_service import duty_roster_ids, lock_schedule
    await lock_schedule(db, org)
    log=(await db.execute(select(DailyLog).where(DailyLog.org_id==org,DailyLog.site_id==body.site_id,DailyLog.log_date==body.log_date))).scalar_one_or_none(); existed=bool(log); now=datetime.now(timezone.utc)
    if not log:
        log=DailyLog(org_id=org,zone_id=zone,site_id=body.site_id,submitted_by=user,log_date=body.log_date,submission_time=now,overall_status=body.overall_status,notes=body.notes,created_by=user); db.add(log); await db.flush()
    log.overall_status,log.notes,log.submitted_by=body.overall_status,body.notes,user
    inputs=list(body.attendance)
    roster_ids = await duty_roster_ids(db, org, body.site_id, body.log_date)
    if not inputs:
        inputs=[AttendanceInput(employee_id=employee_id) for employee_id in sorted(roster_ids)]
    ids={x.employee_id for x in inputs}; employees=(await db.execute(select(Employee).where(Employee.id.in_(ids),Employee.org_id==org))).scalars().all() if ids else []; emap={x.id:x for x in employees}
    old=(await db.execute(select(DailyLogAttendance).where(DailyLogAttendance.log_id==log.id))).scalars().all(); amap={x.employee_id:x for x in old}
    for item in inputs:
        emp=emap.get(item.employee_id)
        if not emp: raise HTTPException(400,f"Invalid employee {item.employee_id}")
        if item.employee_id not in roster_ids:
            raise HTTPException(403 if role == "site_manager" else 400, "Attendance guard is on leave or not assigned to this site on the log date")
        if role == "site_manager" and emp.employment_status not in ACTIVE_EMPLOYMENT_STATUSES:
            raise HTTPException(403, "Attendance must be for current staff at this site")
        rec=amap.get(item.employee_id)
        if not rec:
            rec=DailyLogAttendance(org_id=org,log_id=log.id,employee_id=emp.id,employee_name=f"{emp.first_name} {emp.last_name}".strip(),guard_no=emp.guard_no,shift_assignment=item.shift_assignment,morning_status="na",evening_status="na",created_by=user); db.add(rec)
        assignment = rec.shift_assignment if existed and (log.morning_submitted or log.evening_submitted) else item.shift_assignment
        rec.shift_assignment=assignment
        if body.shift_being_submitted=="morning":
            rec.morning_status="na" if assignment=="evening" else item.morning_status
            rec.morning_notes=item.morning_notes
            if not log.evening_submitted: rec.evening_status="na" if assignment=="morning" else item.evening_status
        else:
            rec.evening_status="na" if assignment=="morning" else item.evening_status
            rec.evening_notes=item.evening_notes
            if not log.morning_submitted: rec.morning_status="na" if assignment=="evening" else item.morning_status
    if body.shift_being_submitted=="morning": log.morning_submitted=True; log.morning_submitted_at=now
    else: log.evening_submitted=True; log.evening_submitted_at=now
    log.log_status=calc_status(log)
    for i in body.incidents:
        dup=(await db.execute(select(DailyLogIncident).where(DailyLogIncident.log_id==log.id,DailyLogIncident.incident_type==i.incident_type,DailyLogIncident.description==i.description))).scalar_one_or_none()
        if not dup: db.add(DailyLogIncident(org_id=org,log_id=log.id,incident_type=i.incident_type,description=i.description,severity=i.severity,reported_by=i.reported_by,created_by=user))
    await db.commit(); await db.refresh(log)
    return await build_detail(log,db,"Log exists, updating..." if existed else None, site_manager=role == "site_manager")

class DailyLogListSummary(DailyLogSummary):
    region_name: Optional[str] = None
    guard_count: int = 0
    morning_present: int = 0
    evening_present: int = 0


class DailyLogPage(BaseModel):
    data: List[DailyLogListSummary]
    total: int
    page: int
    total_pages: int


def list_summary_query(logs_query):
    """Aggregate only selected logs; independent joins avoid child-row multiplication."""
    from models.auth import User

    logs = logs_query.subquery("selected_logs")
    dl = logs.c
    attendance = select(
        func.count().label("guard_count"),
        func.count().filter(DailyLogAttendance.morning_status == "present").label("morning_present"),
        func.count().filter(DailyLogAttendance.evening_status == "present").label("evening_present"),
    ).where(
        DailyLogAttendance.log_id == dl.id,
        DailyLogAttendance.org_id == dl.org_id,
    ).lateral("attendance_counts")
    incidents = select(func.count().label("incident_count")).where(
        DailyLogIncident.log_id == dl.id,
        DailyLogIncident.org_id == dl.org_id,
    ).lateral("incident_counts")
    return select(
        dl.id, dl.site_id, Site.site_name, dl.zone_id, Zone.zone_name,
        Region.region_name, dl.log_date, dl.submission_time, dl.overall_status,
        dl.log_status, dl.morning_submitted, dl.evening_submitted,
        func.trim(User.first_name + " " + User.last_name).label("submitted_by_name"),
        attendance.c.guard_count,
        attendance.c.guard_count.label("total_guards"),
        attendance.c.morning_present, attendance.c.evening_present,
        (attendance.c.morning_present + attendance.c.evening_present).label("present_count"),
        incidents.c.incident_count,
    ).select_from(logs).outerjoin(
        Site, (Site.id == dl.site_id) & (Site.org_id == dl.org_id),
    ).outerjoin(
        Region, (Region.id == Site.region_id) & (Region.org_id == dl.org_id),
    ).outerjoin(
        # Logs retain their historical zone after a region is transferred.
        Zone, (Zone.id == dl.zone_id) & (Zone.org_id == dl.org_id),
    ).outerjoin(
        User, (User.id == dl.submitted_by) & (User.org_id == dl.org_id),
    ).outerjoin(attendance, true()).outerjoin(incidents, true()).order_by(
        dl.log_date.desc(), dl.id.desc(),
    )


async def list_impl(db, token_data, zone_id=None, site_id=None, log_date=None,
                    date_from=None, date_to=None, log_status=None, page=1, limit=None):
    org, user = UUID(token_data["org_id"]), UUID(token_data["sub"])
    q = select(DailyLog.__table__).where(DailyLog.org_id == org)
    site_ids = await get_site_ids_for_user(user, token_data.get("role"), org, db)
    if site_ids is not None:
        q = q.where(DailyLog.site_id.in_(site_ids))
    allowed = await get_zone_ids_for_user(user, token_data.get("role", ""), org, db)
    if allowed is not None:
        q = q.where(DailyLog.zone_id.in_(allowed))
    if zone_id:
        q = q.where(DailyLog.zone_id == zone_id)
    if site_id:
        q = q.where(DailyLog.site_id == site_id)
    if log_date:
        q = q.where(DailyLog.log_date == log_date)
    if date_from:
        q = q.where(DailyLog.log_date >= date_from)
    if date_to:
        q = q.where(DailyLog.log_date <= date_to)
    if log_status:
        q = q.where(DailyLog.log_status != "complete" if log_status == "pending" else DailyLog.log_status == log_status)
    total = None
    if limit is not None:
        total = (await db.execute(select(func.count()).select_from(q.subquery()))).scalar_one()
    q = q.order_by(DailyLog.log_date.desc(), DailyLog.id.desc())
    if limit is not None:
        q = q.limit(limit).offset((page - 1) * limit)
    rows = (await db.execute(list_summary_query(q))).mappings().all()
    if limit is None:
        return rows
    return {"data": rows, "total": total, "page": page, "total_pages": (total + limit - 1) // limit}


@router.get("/sites/{site_id}", response_model=List[DailyLogSummary])
async def site_logs(site_id: UUID, date_from: Optional[date] = None, date_to: Optional[date] = None,
                    db: AsyncSession = Depends(get_db), token_data: dict = Depends(get_token_data)):
    # Preserve the complete site-history array consumed by the site detail page.
    return await list_impl(db, token_data, site_id=site_id, date_from=date_from, date_to=date_to)


@router.get("", response_model=DailyLogPage)
async def all_logs(zone_id: Optional[UUID] = None, site_id: Optional[UUID] = None,
                   log_date: Optional[date] = None, date_from: Optional[date] = None,
                   date_to: Optional[date] = None, log_status: Optional[str] = None,
                   page: int = Query(1, ge=1), limit: int = Query(25, ge=1, le=50),
                   all_dates: bool = False, db: AsyncSession = Depends(get_db),
                   token_data: dict = Depends(get_token_data)):
    if not all_dates and log_date is None and date_from is None and date_to is None:
        date_from = datetime.now(timezone(timedelta(hours=3))).date() - timedelta(days=30)
    return await list_impl(db, token_data, zone_id, site_id, log_date, date_from, date_to,
                           log_status, page, limit)

@router.get("/{log_id}",response_model=DailyLogDetail)
async def get_log(log_id:UUID,db:AsyncSession=Depends(get_db),token_data:dict=Depends(get_token_data)):
    org,user,role=UUID(token_data["org_id"]),UUID(token_data["sub"]),token_data.get("role",""); log=(await db.execute(select(DailyLog).where(DailyLog.id==log_id,DailyLog.org_id==org))).scalar_one_or_none()
    if not log: raise HTTPException(404,"Log not found")
    await require_site_access(log.site_id, user, role, org, db)
    allowed=await get_zone_ids_for_user(user,role,org,db)
    if allowed is not None and log.zone_id not in allowed: raise HTTPException(403,"Not authorized to view this log")
    return await build_detail(log,db,site_manager=role == "site_manager")
