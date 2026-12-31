"""Shared date-aware leave checks; no entitlement or payroll calculations."""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from fastapi import HTTPException
from sqlalchemy import select, or_, update, delete
from sqlalchemy.dialects.postgresql import insert
from models.leave import LeaveType, LeaveRequest, LeaveReliever
from models.employee import Employee
from models.allocation import EmployeeSiteAllocation
from models.enums import ACTIVE_EMPLOYMENT_STATUSES, AvailabilityStatus, EmployeeType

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
        if await allocation_conflicts(db, org_id, employee_id, start, end):
            raise HTTPException(400, "Reliever is allocated during these dates")


def require_guard(employee, message="Leave and relief cover require an active guard"):
    if employee.employment_status not in ACTIVE_EMPLOYMENT_STATUSES or employee.employee_type != EmployeeType.GUARD:
        raise HTTPException(400, message)


# ---------- Site allocations. end_date is the last day at the site (inclusive). ----------

async def allocation_conflicts(db, org_id, employee_ids, start, end=None):
    """Allocation rows clashing with a new period from start to end (None = open-ended), for one or many employees.

    A new period may start on another allocation's end_date (handover day).
    """
    ids = list(employee_ids) if isinstance(employee_ids, (list, set, tuple)) else [employee_ids]
    if not ids:
        return []
    query = select(EmployeeSiteAllocation).where(
        EmployeeSiteAllocation.org_id == org_id, EmployeeSiteAllocation.employee_id.in_(ids),
        EmployeeSiteAllocation.status != "cancelled",
        or_(EmployeeSiteAllocation.end_date.is_(None), EmployeeSiteAllocation.end_date > start),
    )
    if end is not None:
        query = query.where(EmployeeSiteAllocation.start_date <= end)
    return (await db.execute(query.order_by(EmployeeSiteAllocation.start_date))).scalars().all()


async def allocation_blockers(db, org_id, employee_ids, start, end=None):
    """{employee_id: reason} for guards who cannot take a period; shared by the guard picker and allocate.

    Open-ended (permanent allocation): only leave covering the start date blocks, later leave does not.
    With an end (relief-cover search): leave anywhere in the window blocks. Relief reservations always block.
    """
    ids = list(employee_ids)
    if not ids:
        return {}
    last = end or date.max
    reasons = {}
    for cover in (await db.execute(cover_query(org_id, start, last).where(
        LeaveReliever.reliever_employee_id.in_(ids),
    ))).scalars().all():
        reasons[cover.reliever_employee_id] = "Guard already has relief cover for these dates"
    for employee_id in (await db.execute(select(LeaveRequest.employee_id).where(
        LeaveRequest.org_id == org_id, LeaveRequest.employee_id.in_(ids),
        LeaveRequest.status.in_(("pending", "approved")),
        LeaveRequest.start_date <= (end or start), LeaveRequest.end_date >= start,
    ))).scalars().all():
        reasons[employee_id] = "Guard has overlapping pending or approved leave"
    for row in await allocation_conflicts(db, org_id, ids, start, end):
        reasons[row.employee_id] = (
            "Guard is already allocated to a site" if row.end_date is None
            else f"Guard is allocated to a site until {row.end_date}")
    return reasons


def close_allocation(row, last_day):
    """End an allocation on last_day; one that would end before it starts never happened, so it is cancelled."""
    if last_day < row.start_date:
        row.status, row.end_date = "cancelled", row.start_date - timedelta(days=1)
    else:
        row.status, row.end_date = "ended", last_day


def open_allocations(today):
    """Rows still to be closed when a guard or site leaves: active ones and those scheduled to end later."""
    return or_(EmployeeSiteAllocation.status == "active",
               (EmployeeSiteAllocation.status == "ended") & (EmployeeSiteAllocation.end_date > today))


async def current_allocations(db, org_id, employees, today=None):
    """{employee_id: allocation} for the site each employee is at today, from rows dated today."""
    today = today or local_today()
    stored = {e.id: e.current_site_id for e in employees}
    if not stored:
        return {}
    rows = (await db.execute(select(EmployeeSiteAllocation).where(
        EmployeeSiteAllocation.org_id == org_id, EmployeeSiteAllocation.employee_id.in_(stored),
        EmployeeSiteAllocation.status != "cancelled", EmployeeSiteAllocation.start_date <= today,
        or_(EmployeeSiteAllocation.end_date.is_(None), EmployeeSiteAllocation.end_date >= today),
    ).order_by(EmployeeSiteAllocation.start_date, EmployeeSiteAllocation.created_at))).scalars().all()
    result = {}
    for row in sorted(rows, key=lambda r: r.status == "active"):
        # On its last day a row counts unless the guard was already released today (the stored site was cleared).
        if row.status == "active" or row.end_date is None or row.end_date > today or stored[row.employee_id] == row.site_id:
            result[row.employee_id] = row
    return result


async def sync_current_sites(db, org_id, employees, today=None):
    """Mirror today's allocation rows onto current_site_id/availability_status. Flush row changes first."""
    current = await current_allocations(db, org_id, employees, today)
    for employee in employees:
        row = current.get(employee.id)
        employee.current_site_id = row.site_id if row else None
        employee.availability_status = AvailabilityStatus.ALLOCATED if row else AvailabilityStatus.AVAILABLE


def _local_day(moment):
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(ZoneInfo("Africa/Dar_es_Salaam")).date()


async def apply_due_allocations(db, org_id):
    """Apply changes scheduled in advance whose date has arrived; returns the number of employees updated.

    Rows that were not scheduled ahead are left alone: this never repairs old inconsistent data.
    """
    today = local_today()
    pairs = (await db.execute(select(EmployeeSiteAllocation, Employee).join(
        Employee, Employee.id == EmployeeSiteAllocation.employee_id,
    ).where(
        EmployeeSiteAllocation.org_id == org_id, Employee.org_id == org_id,
        or_(
            (EmployeeSiteAllocation.status == "active") & (EmployeeSiteAllocation.start_date <= today)
            & Employee.current_site_id.is_distinct_from(EmployeeSiteAllocation.site_id),
            (EmployeeSiteAllocation.status == "ended") & (EmployeeSiteAllocation.end_date < today)
            & (Employee.current_site_id == EmployeeSiteAllocation.site_id),
        ),
    ))).all()
    due = {employee.id: employee for row, employee in pairs if (
        _local_day(row.created_at) < row.start_date if row.status == "active"
        else _local_day(row.updated_at or row.created_at) <= row.end_date)}
    before = {key: employee.current_site_id for key, employee in due.items()}
    await sync_current_sites(db, org_id, list(due.values()), today)
    await db.flush()
    return sum(employee.current_site_id != before[key] for key, employee in due.items())


def away_employee_ids(org_id, today):
    """Guards away on approved leave today, including overdue returns (filter for the employee list)."""
    return select(LeaveRequest.employee_id).where(
        LeaveRequest.org_id == org_id, LeaveRequest.status == "approved",
        LeaveRequest.actual_return_date.is_(None), LeaveRequest.start_date <= today,
    )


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
        EmployeeSiteAllocation.status != "cancelled", EmployeeSiteAllocation.start_date <= day,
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
