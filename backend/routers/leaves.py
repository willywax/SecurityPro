"""Guard leave workflow. Payroll and entitlement calculations are deferred."""
from datetime import date, datetime, timezone
from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from db.dependencies import get_db
from middleware.zone_scope import get_zone_ids_for_user
from models.auth import User
from models.employee import Employee, EmployeeContract, EmployeeDocument
from models.enums import ContractStatus
from models.leave import LeaveType, LeaveRequest, LeaveReliever
from models.site import Site
from models.zone import Region
from services.leave_service import (
    calendar_days, leave_flags, used_days, local_today, require_guard, ensure_free,
    lock_schedule,
)
from utils.auth import get_token_data

router = APIRouter(tags=["Leave"])
MANAGE_ROLES = {"admin", "director", "hr"}
READ_ROLES = MANAGE_ROLES | {"zone_manager"}
LeaveStatus = Literal["pending", "approved", "rejected", "cancelled", "completed"]


class TypeInput(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    days_allowed: int | None = Field(default=None, ge=0)
    cycle_months: int | None = Field(default=None, gt=0)
    pay_rule: Literal["full", "half", "unpaid", "tiered"] = "full"
    full_pay_days: int | None = Field(default=None, ge=0)
    requires_document: bool = False
    active: bool = True


class TypeResponse(TypeInput):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    org_id: UUID


class RequestInput(BaseModel):
    employee_id: UUID
    leave_type_id: UUID
    start_date: date
    end_date: date
    reason: str = Field(min_length=1, max_length=5000)
    document_url: str | None = None

    @model_validator(mode="after")
    def dates(self):
        if self.end_date < self.start_date:
            raise ValueError("End date must be on or after start date")
        return self


class RequestResponse(RequestInput):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    org_id: UUID
    days: int
    status: LeaveStatus
    requested_by: UUID | None
    decided_by: UUID | None = None
    decided_at: datetime | None = None
    decision_note: str | None = None
    actual_return_date: date | None = None
    created_at: datetime
    on_leave: bool = False
    overdue_return: bool = False
    warnings: list[str] = Field(default_factory=list)


class RequestList(BaseModel):
    leave_requests: list[RequestResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class DecisionInput(BaseModel):
    decision_note: str | None = Field(default=None, max_length=5000)


class ReturnInput(BaseModel):
    actual_return_date: date


class RelieverInput(BaseModel):
    reliever_employee_id: UUID
    site_id: UUID
    start_date: date
    end_date: date

    @model_validator(mode="after")
    def dates(self):
        if self.end_date < self.start_date:
            raise ValueError("End date must be on or after start date")
        return self


class RelieverResponse(RelieverInput):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    leave_request_id: UUID


def identity(token, manage=False):
    role = token.get("role", "")
    if role not in (MANAGE_ROLES if manage else READ_ROLES):
        raise HTTPException(403, "Not authorized to manage leave" if manage else "Not authorized to access leave")
    return UUID(token["org_id"]), UUID(token["sub"]), role


async def scoped_employees(db, token):
    org, user, role = identity(token)
    query = select(Employee).where(Employee.org_id == org)
    allowed = await get_zone_ids_for_user(user, role, org, db)
    if allowed is not None:
        query = query.where(Employee.region_id.in_(select(Region.id).where(
            Region.org_id == org, Region.zone_id.in_(allowed),
        )))
    return query


async def employee_for(db, token, employee_id):
    employee = (await db.execute((await scoped_employees(db, token)).where(Employee.id == employee_id))).scalar_one_or_none()
    if employee is None:
        raise HTTPException(404, "Guard not found in your scope")
    return employee


async def request_for(db, token, request_id):
    org, _, _ = identity(token)
    query = select(LeaveRequest).where(
        LeaveRequest.id == request_id, LeaveRequest.org_id == org,
        LeaveRequest.employee_id.in_((await scoped_employees(db, token)).with_only_columns(Employee.id)),
    )
    request = (await db.execute(query)).scalar_one_or_none()
    if request is None:
        raise HTTPException(404, "Leave request not found")
    return request


def response(request, warnings=None):
    result = RequestResponse.model_validate(request)
    for key, value in leave_flags(request).items():
        setattr(result, key, value)
    result.warnings = warnings or []
    return result


async def contract_warnings(db, request):
    contract = (await db.execute(select(EmployeeContract).where(
        EmployeeContract.org_id == request.org_id, EmployeeContract.employee_id == request.employee_id,
        EmployeeContract.status == ContractStatus.ACTIVE,
    ).order_by(EmployeeContract.start_date.desc()).limit(1))).scalar_one_or_none()
    if contract and contract.end_date and request.end_date > contract.end_date:
        return ["Leave extends past the current contract end date"]
    return []


async def validate_document(db, org, employee_id, path, required):
    if not path:
        if required:
            raise HTTPException(400, "This leave type requires an employee document")
        return
    document = (await db.execute(select(EmployeeDocument.id).where(
        EmployeeDocument.org_id == org, EmployeeDocument.employee_id == employee_id,
        EmployeeDocument.gcs_path == path,
    ).limit(1))).first()
    if not document:
        raise HTTPException(400, "Document must be an existing document belonging to this guard")


@router.get("/leave-types", response_model=list[TypeResponse])
async def list_types(db: AsyncSession = Depends(get_db), token: dict = Depends(get_token_data)):
    org, _, _ = identity(token)
    return (await db.execute(select(LeaveType).where(LeaveType.org_id == org).order_by(LeaveType.name))).scalars().all()


@router.post("/leave-types", response_model=TypeResponse, status_code=201)
async def create_type(body: TypeInput, db: AsyncSession = Depends(get_db), token: dict = Depends(get_token_data)):
    org, user, _ = identity(token, manage=True)
    await lock_schedule(db, org)
    if (await db.execute(select(LeaveType.id).where(LeaveType.org_id == org, LeaveType.name == body.name))).first():
        raise HTTPException(400, "Leave type name already exists")
    row = LeaveType(org_id=org, created_by=user, **body.model_dump())
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


@router.put("/leave-types/{type_id}", response_model=TypeResponse)
async def update_type(type_id: UUID, body: TypeInput, db: AsyncSession = Depends(get_db), token: dict = Depends(get_token_data)):
    org, _, _ = identity(token, manage=True)
    await lock_schedule(db, org)
    row = (await db.execute(select(LeaveType).where(LeaveType.id == type_id, LeaveType.org_id == org))).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, "Leave type not found")
    if (await db.execute(select(LeaveType.id).where(LeaveType.org_id == org, LeaveType.name == body.name, LeaveType.id != type_id))).first():
        raise HTTPException(400, "Leave type name already exists")
    for key, value in body.model_dump().items():
        setattr(row, key, value)
    await db.commit()
    await db.refresh(row)
    return row


@router.get("/leave-requests", response_model=RequestList)
async def list_requests(employee_id: UUID | None = None, status: LeaveStatus | None = None,
                        overdue_return: bool = False, page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=100),
                        db: AsyncSession = Depends(get_db), token: dict = Depends(get_token_data)):
    org, _, _ = identity(token)
    query = select(LeaveRequest).where(LeaveRequest.org_id == org,
        LeaveRequest.employee_id.in_((await scoped_employees(db, token)).with_only_columns(Employee.id)))
    if employee_id:
        query = query.where(LeaveRequest.employee_id == employee_id)
    if status:
        query = query.where(LeaveRequest.status == status)
    if overdue_return:
        query = query.where(LeaveRequest.status == "approved", LeaveRequest.end_date < local_today(), LeaveRequest.actual_return_date.is_(None))
    total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar_one()
    rows = (await db.execute(query.order_by(LeaveRequest.created_at.desc(), LeaveRequest.id).offset((page - 1) * page_size).limit(page_size))).scalars().all()
    return dict(leave_requests=[response(r) for r in rows], total=total, page=page, page_size=page_size, total_pages=(total + page_size - 1) // page_size)


@router.post("/leave-requests", response_model=RequestResponse, status_code=201)
async def create_request(body: RequestInput, db: AsyncSession = Depends(get_db), token: dict = Depends(get_token_data)):
    org, user, _ = identity(token)
    await lock_schedule(db, org)
    employee = await employee_for(db, token, body.employee_id)
    require_guard(employee)
    kind = (await db.execute(select(LeaveType).where(LeaveType.org_id == org, LeaveType.id == body.leave_type_id))).scalar_one_or_none()
    if kind is None or not kind.active:
        raise HTTPException(400, "Leave type is inactive or unavailable")
    await validate_document(db, org, employee.id, body.document_url, kind.requires_document)
    await ensure_free(db, org, employee.id, body.start_date, body.end_date)
    row = LeaveRequest(org_id=org, created_by=user, requested_by=user, days=calendar_days(body.start_date, body.end_date), **body.model_dump())
    db.add(row)
    warnings = await contract_warnings(db, row)
    await db.commit()
    await db.refresh(row)
    return response(row, warnings)


@router.get("/leave-requests/{request_id}", response_model=RequestResponse)
async def get_request(request_id: UUID, db: AsyncSession = Depends(get_db), token: dict = Depends(get_token_data)):
    row = await request_for(db, token, request_id)
    return response(row, await contract_warnings(db, row))


def check_decision(request, user_id, linked_employee_id):
    if request.status != "pending":
        raise HTTPException(400, "Only pending requests can be decided")
    if request.requested_by == user_id or request.employee_id == linked_employee_id:
        raise HTTPException(403, "You cannot decide your own leave request")


async def decide(request_id, body, db, token, approved):
    org, user, _ = identity(token, manage=True)
    await lock_schedule(db, org)
    row = await request_for(db, token, request_id)
    linked = (await db.execute(select(User.employee_id).where(User.id == user, User.org_id == org))).scalar_one_or_none()
    check_decision(row, user, linked)
    warnings = []
    if approved:
        require_guard(await employee_for(db, token, row.employee_id))
        kind = (await db.execute(select(LeaveType).where(LeaveType.id == row.leave_type_id, LeaveType.org_id == org))).scalar_one()
        if not kind.active:
            raise HTTPException(400, "Leave type is inactive")
        await validate_document(db, org, row.employee_id, row.document_url, kind.requires_document)
        await ensure_free(db, org, row.employee_id, row.start_date, row.end_date, exclude_request=row.id)
        covers = (await db.execute(select(LeaveReliever).where(LeaveReliever.org_id == org, LeaveReliever.leave_request_id == row.id))).scalars().all()
        for cover in covers:
            await validate_relief(db, token, row, cover, exclude_request=row.id)
        warnings = await contract_warnings(db, row)
    row.status = "approved" if approved else "rejected"
    row.decided_by, row.decided_at, row.decision_note = user, datetime.now(timezone.utc), body.decision_note
    await db.commit()
    await db.refresh(row)
    return response(row, warnings)


@router.post("/leave-requests/{request_id}/approve", response_model=RequestResponse)
async def approve(request_id: UUID, body: DecisionInput, db: AsyncSession = Depends(get_db), token: dict = Depends(get_token_data)):
    return await decide(request_id, body, db, token, True)


@router.post("/leave-requests/{request_id}/reject", response_model=RequestResponse)
async def reject(request_id: UUID, body: DecisionInput, db: AsyncSession = Depends(get_db), token: dict = Depends(get_token_data)):
    return await decide(request_id, body, db, token, False)


@router.post("/leave-requests/{request_id}/cancel", response_model=RequestResponse)
async def cancel(request_id: UUID, body: DecisionInput, db: AsyncSession = Depends(get_db), token: dict = Depends(get_token_data)):
    org, user, role = identity(token)
    await lock_schedule(db, org)
    row = await request_for(db, token, request_id)
    if row.status not in ("pending", "approved"):
        raise HTTPException(400, "Only pending or future approved leave can be cancelled")
    if role == "zone_manager" and (row.requested_by != user or row.status != "pending"):
        raise HTTPException(403, "Zone managers may cancel only their own pending requests")
    if row.status == "approved" and row.start_date <= local_today():
        raise HTTPException(400, "Record a return for leave that has already started")
    row.status, row.decided_by, row.decided_at, row.decision_note = "cancelled", user, datetime.now(timezone.utc), body.decision_note
    await db.commit()
    await db.refresh(row)
    return response(row)


@router.post("/leave-requests/{request_id}/return", response_model=RequestResponse)
async def record_return(request_id: UUID, body: ReturnInput, db: AsyncSession = Depends(get_db), token: dict = Depends(get_token_data)):
    org, _, _ = identity(token, manage=True)
    await lock_schedule(db, org)
    row = await request_for(db, token, request_id)
    if row.status != "approved":
        raise HTTPException(400, "Only approved leave can be completed")
    row.days = used_days(row.start_date, row.end_date, body.actual_return_date)
    row.actual_return_date, row.status = body.actual_return_date, "completed"
    await db.commit()
    await db.refresh(row)
    return response(row)


async def validate_relief(db, token, request, body, exclude_request=None):
    from models.allocation import EmployeeSiteAllocation
    org, _, _ = identity(token)
    if body.reliever_employee_id == request.employee_id:
        raise HTTPException(400, "A guard cannot relieve their own leave")
    if body.start_date < request.start_date or body.end_date > request.end_date:
        raise HTTPException(400, "Relief dates must fall within the leave dates")
    employee = await employee_for(db, token, body.reliever_employee_id)
    require_guard(employee)
    site = (await db.execute(select(Site).where(Site.id == body.site_id, Site.org_id == org))).scalar_one_or_none()
    if not site or site.status != "active" or not site.region_id or site.region_id != employee.region_id:
        raise HTTPException(400, "Reliever must be in the active site's region")
    allocation = (await db.execute(select(EmployeeSiteAllocation.id).where(
        EmployeeSiteAllocation.org_id == org, EmployeeSiteAllocation.employee_id == request.employee_id,
        EmployeeSiteAllocation.site_id == site.id, EmployeeSiteAllocation.start_date <= body.start_date,
        (EmployeeSiteAllocation.end_date.is_(None)) | (EmployeeSiteAllocation.end_date >= body.end_date),
    ).limit(1))).first()
    if not allocation:
        raise HTTPException(400, "Leave guard must be allocated to this site for the cover dates")
    await ensure_free(db, org, employee.id, body.start_date, body.end_date, allocations=True, exclude_request=exclude_request)


@router.get("/leave-requests/{request_id}/relievers", response_model=list[RelieverResponse])
async def list_relievers(request_id: UUID, db: AsyncSession = Depends(get_db), token: dict = Depends(get_token_data)):
    row = await request_for(db, token, request_id)
    return (await db.execute(select(LeaveReliever).where(LeaveReliever.org_id == row.org_id, LeaveReliever.leave_request_id == row.id))).scalars().all()


@router.post("/leave-requests/{request_id}/relievers", response_model=RelieverResponse, status_code=201)
async def add_reliever(request_id: UUID, body: RelieverInput, db: AsyncSession = Depends(get_db), token: dict = Depends(get_token_data)):
    org, user, _ = identity(token)
    await lock_schedule(db, org)
    row = await request_for(db, token, request_id)
    if row.status not in ("pending", "approved"):
        raise HTTPException(400, "Cover requires pending or approved leave")
    await validate_relief(db, token, row, body)
    cover = LeaveReliever(org_id=org, created_by=user, leave_request_id=row.id, **body.model_dump())
    db.add(cover)
    await db.commit()
    await db.refresh(cover)
    return cover


@router.delete("/leave-requests/{request_id}/relievers/{reliever_id}")
async def remove_reliever(request_id: UUID, reliever_id: UUID, db: AsyncSession = Depends(get_db), token: dict = Depends(get_token_data)):
    org, _, _ = identity(token)
    await lock_schedule(db, org)
    row = await request_for(db, token, request_id)
    cover = (await db.execute(select(LeaveReliever).where(LeaveReliever.org_id == org,
        LeaveReliever.leave_request_id == row.id, LeaveReliever.id == reliever_id))).scalar_one_or_none()
    if cover is None:
        raise HTTPException(404, "Reliever not found")
    if row.status != "pending" and cover.start_date <= local_today():
        raise HTTPException(400, "Historical relief cover cannot be deleted")
    await db.delete(cover)
    await db.commit()
    return {"message": "Relief cover removed"}
