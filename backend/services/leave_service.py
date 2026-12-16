"""Shared date-aware leave checks; no entitlement or payroll calculations."""
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo
from fastapi import HTTPException
from sqlalchemy import select, or_, update, delete
from sqlalchemy.dialects.postgresql import insert
from models.leave import LeaveType, LeaveRequest, LeaveReliever
from models.employee import Employee
from models.allocation import EmployeeSiteAllocation
from models.enums import ACTIVE_EMPLOYMENT_STATUSES, EmployeeType

LEAVE_SEEDS = [
    dict(name="Annual", days_allowed=28, cycle_months=12, pay_rule="full"),
    dict(name="Sick", days_allowed=126, cycle_months=36, pay_rule="tiered", full_pay_days=63, requires_document=True),
    dict(name="Paternity", days_allowed=3, cycle_months=12, pay_rule="full"),
    dict(name="Emergency", days_allowed=30, cycle_months=12, pay_rule="unpaid"),
    dict(name="Maternity", active=False),
    dict(name="Compassionate", active=False),
]


async def lock_schedule(db, org_id):
    """Serialize schedule writes per tenant, including allocation and offboarding."""
    from models.organization import Organization
    await db.execute(select(Organization.id).where(Organization.id == org_id).with_for_update())


def local_today():
    return datetime.now(ZoneInfo("Africa/Dar_es_Salaam")).date()


def calendar_days(start, end):
    if end < start:
        raise HTTPException(400, "End date must be on or after start date")
    return (end - start).days + 1


def leave_flags(request, today=None):
    today = today or local_today()
    approved = request.status == "approved" and request.actual_return_date is None
    return {"on_leave": approved and request.start_date <= today <= request.end_date,
            "overdue_return": approved and request.end_date < today}


def used_days(start, end, returned):
    if returned < start or returned > local_today():
        raise HTTPException(400, "Return date must be between leave start and today")
    return min(calendar_days(start, end), (returned - start).days)


async def seed_leave_types(db, org_id):
    for seed in LEAVE_SEEDS:
        values = dict(org_id=org_id, active=True, requires_document=False, pay_rule="full")
        values.update(seed)
        await db.execute(insert(LeaveType).values(**values).on_conflict_do_nothing(constraint="uq_leave_types_org_name"))


def leave_overlap(org_id, employee_id, start, end, statuses=("pending", "approved")):
    return select(LeaveRequest.id).where(
        LeaveRequest.org_id == org_id, LeaveRequest.employee_id == employee_id,
        LeaveRequest.status.in_(statuses), LeaveRequest.start_date <= end, LeaveRequest.end_date >= start,
    )


def cover_query(org_id, start, end):
    # Completed requests retain historical cover, truncated at the first day back.
    return select(LeaveReliever).join(LeaveRequest, LeaveRequest.id == LeaveReliever.leave_request_id).where(
        LeaveReliever.org_id == org_id, LeaveRequest.org_id == org_id,
        LeaveRequest.status.in_(("pending", "approved", "completed")),
        LeaveReliever.start_date <= end, LeaveReliever.end_date >= start,
        or_(LeaveRequest.actual_return_date.is_(None), LeaveRequest.actual_return_date > start),
    )


async def ensure_free(db, org_id, employee_id, start, end, *, allocations=False, exclude_request=None):
    query = leave_overlap(org_id, employee_id, start, end)
    if exclude_request:
        query = query.where(LeaveRequest.id != exclude_request)
    if (await db.execute(query.limit(1))).first():
        raise HTTPException(400, "Guard has overlapping pending or approved leave")
    cover = cover_query(org_id, start, end).where(LeaveReliever.reliever_employee_id == employee_id)
    if exclude_request:
        cover = cover.where(LeaveReliever.leave_request_id != exclude_request)
    if (await db.execute(cover.limit(1))).first():
        raise HTTPException(400, "Guard already has relief cover for these dates")
    if allocations:
        allocation = select(EmployeeSiteAllocation.id).where(
            EmployeeSiteAllocation.org_id == org_id, EmployeeSiteAllocation.employee_id == employee_id,
            EmployeeSiteAllocation.start_date <= end,
            or_(EmployeeSiteAllocation.end_date.is_(None), EmployeeSiteAllocation.end_date >= start),
        )
        if (await db.execute(allocation.limit(1))).first():
            raise HTTPException(400, "Reliever is allocated during these dates")


def require_guard(employee):
    if employee.employment_status not in ACTIVE_EMPLOYMENT_STATUSES or employee.employee_type != EmployeeType.GUARD:
        raise HTTPException(400, "Leave and relief cover require an active guard")


async def employee_leave_flags(db, org_id, ids):
    if not ids:
        return {}
    rows = (await db.execute(select(LeaveRequest).where(
        LeaveRequest.org_id == org_id, LeaveRequest.employee_id.in_(ids),
        LeaveRequest.status == "approved", LeaveRequest.actual_return_date.is_(None),
    ))).scalars().all()
    result = {}
    today = local_today()
    for row in rows:
        flags = result.setdefault(row.employee_id, {"on_leave": False, "overdue_return": False})
        for key, value in leave_flags(row, today).items():
            flags[key] |= value
    return result


async def duty_roster_ids(db, org_id, site_id, day):
    allocations = select(EmployeeSiteAllocation.employee_id).where(
        EmployeeSiteAllocation.org_id == org_id, EmployeeSiteAllocation.site_id == site_id,
        EmployeeSiteAllocation.start_date <= day,
        or_(EmployeeSiteAllocation.end_date.is_(None), EmployeeSiteAllocation.end_date >= day),
    )
    ids = set((await db.execute(allocations)).scalars().all())
    covers = (await db.execute(cover_query(org_id, day, day).where(
        LeaveReliever.site_id == site_id, LeaveRequest.status.in_(("approved", "completed")),
    ))).scalars().all()
    ids.update(c.reliever_employee_id for c in covers)
    absent = select(LeaveRequest.employee_id).where(
        LeaveRequest.org_id == org_id, LeaveRequest.employee_id.in_(ids),
        LeaveRequest.status.in_(("approved", "completed")),
        LeaveRequest.start_date <= day, LeaveRequest.end_date >= day,
        or_(LeaveRequest.actual_return_date.is_(None), LeaveRequest.actual_return_date > day),
    )
    ids.difference_update((await db.execute(absent)).scalars().all())
    return ids


async def cancel_future_leave(db, org_id, employee_id, last_day, user_id):
    await db.execute(update(LeaveRequest).where(
        LeaveRequest.org_id == org_id, LeaveRequest.employee_id == employee_id,
        LeaveRequest.status.in_(("pending", "approved")), LeaveRequest.start_date > last_day,
    ).values(status="cancelled", decided_by=user_id, decided_at=datetime.now(timezone.utc),
             decision_note="Cancelled on offboarding"))
    # Offboarding a reliever releases future cover; retain cover already worked.
    await db.execute(delete(LeaveReliever).where(
        LeaveReliever.org_id == org_id, LeaveReliever.reliever_employee_id == employee_id,
        LeaveReliever.start_date > last_day,
    ))
    await db.execute(update(LeaveReliever).where(
        LeaveReliever.org_id == org_id, LeaveReliever.reliever_employee_id == employee_id,
        LeaveReliever.start_date <= last_day, LeaveReliever.end_date > last_day,
    ).values(end_date=last_day))
