"""Additional restrictions for site managers; existing roles keep their checks."""
from uuid import UUID
from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from db.dependencies import get_db
from utils.auth import security, decode_token
from middleware.site_scope import get_site_ids_for_user

SITE_MANAGER_PERMISSIONS = {
    **{key: {"view": True, "create": False, "edit": False, "delete": False}
       for key in ("hr", "clients", "sites", "assets")},
    **{key: {"view": False} for key in ("payroll", "invoices", "payments", "settings", "sms")},
    "daily_logs": {"view": True, "create": True},
    "events": {"view": True, "create": True},
    "allocations": {"view": False, "create": False},
}


async def enforce_site_manager_permissions(request: Request, credentials=Depends(security), db=Depends(get_db)):
    # Public/auth endpoints retain their original authentication behavior.
    if request.url.path.startswith("/api/auth/") or request.url.path in {"/api", "/api/health"}:
        return
    if credentials is None:
        return
    token = decode_token(credentials.credentials)
    if token.get("role") != "site_manager":
        return
    if token.get("type") != "access":
        raise HTTPException(401, "Invalid token type")
    parts = request.url.path.removeprefix("/api/").strip("/").split("/")
    resource = parts[0]
    method = request.method
    if resource == "auth":
        return
    if resource == "notifications":
        return  # This router already restricts every query to the current user.
    if method != "GET":
        if method == "POST" and len(parts) == 1 and resource in {"daily-logs", "events"}:
            return  # Their handlers validate the submitted site and attendance.
        raise HTTPException(403, "Site managers have read-only access to this resource")
    if resource not in {"employees", "sites", "clients", "daily-logs", "events", "allocations", "organization"}:
        raise HTTPException(403, "Not authorized for this resource")
    org, user = UUID(token["org_id"]), UUID(token["sub"])
    allowed = await get_site_ids_for_user(user, "site_manager", org, db)
    from models.employee import Employee
    from models.enums import ACTIVE_EMPLOYMENT_STATUSES
    from models.site import Site
    if resource == "allocations":
        if len(parts) != 4 or parts[1] != "sites" or parts[3] not in {"guards", "duty-roster"}:
            raise HTTPException(403, "Not authorized for allocations")
        if parts[2] not in {str(x) for x in allowed}:
            raise HTTPException(403, "Not authorized for this site")
    if resource == "sites" and len(parts) > 1 and parts[1] not in {str(x) for x in allowed}:
        raise HTTPException(403, "Not authorized for this site")
    if resource == "employees" and len(parts) > 1:
        if parts[1] in {"counts", "for-issuance"}:
            return
        if parts[1] == "inactive":
            raise HTTPException(403, "Not authorized to view former employees")
        try:
            employee_id = UUID(parts[1])
        except ValueError:
            raise HTTPException(403, "Not authorized for this employee")
        employee = (await db.execute(select(Employee.id).where(
            Employee.id == employee_id, Employee.org_id == org,
            Employee.current_site_id.in_(allowed), Employee.employment_status.in_(ACTIVE_EMPLOYMENT_STATUSES),
        ))).scalar_one_or_none()
        if employee is None:
            raise HTTPException(403, "Not authorized for this employee")
    if resource == "clients" and len(parts) > 1:
        try:
            client_id = UUID(parts[1])
        except ValueError:
            raise HTTPException(403, "Not authorized for this client")
        visible = (await db.execute(select(Site.id).where(
            Site.org_id == org, Site.id.in_(allowed), Site.client_id == client_id,
        ).limit(1))).scalar_one_or_none()
        if visible is None:
            raise HTTPException(403, "Not authorized for this client")
