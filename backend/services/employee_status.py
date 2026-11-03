"""Helper for the employee status audit log (employee_status_history)."""
from typing import Optional
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from models.employee import EmployeeStatusHistory


def status_value(status) -> Optional[str]:
    """Normalise an EmploymentStatus enum / string / None to the lowercase value."""
    if status is None:
        return None
    return str(getattr(status, "value", status)).lower()


async def log_status_change(
    employee_id: UUID,
    org_id: UUID,
    previous_status,
    new_status,
    changed_by_id: Optional[UUID],
    reason: Optional[str] = None,
    notes: Optional[str] = None,
    period_number: Optional[int] = None,
    db: AsyncSession = None,
) -> EmployeeStatusHistory:
    """Add a history row to the session. Does NOT commit: the caller's commit makes it atomic
    with the status change. changed_by_id=None means the system (e.g. contract auto-expiry)."""
    row = EmployeeStatusHistory(
        org_id=org_id,
        employee_id=employee_id,
        previous_status=status_value(previous_status),
        new_status=status_value(new_status),
        changed_by=changed_by_id,
        created_by=changed_by_id,
        reason=reason,
        notes=notes,
        employment_period_number=period_number,
    )
    db.add(row)
    return row
