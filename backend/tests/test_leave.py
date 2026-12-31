"""Fast leave regression tests: in-memory SQLite, no server or external services."""
import asyncio
from datetime import date, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy import select
from db.base import Base
from models.auth import User
from models.employee import Employee, EmployeeContract, EmployeeDocument
from models.allocation import EmployeeSiteAllocation
from models.organization import Organization
from models.client import Client
from models.site import Site
from models.zone import Zone, Region
from models.user_zone_assignment import UserZoneAssignment
from models.leave import LeaveType, LeaveRequest, LeaveReliever
from models.daily_log import DailyLog, DailyLogAttendance, DailyLogIncident
from models.enums import EmploymentStatus, EmployeeType
from routers import leaves, allocations, daily_logs
from services import leave_service as service


@pytest.mark.parametrize("start,end,days", [
    (date(2024, 2, 28), date(2024, 3, 1), 3),
    (date(2026, 12, 31), date(2027, 1, 1), 2),
    (date(2026, 1, 1), date(2026, 1, 1), 1),
])
def test_calendar_days(start, end, days):
    assert service.calendar_days(start, end) == days


def test_date_validation_and_early_return(monkeypatch):
    monkeypatch.setattr(service, "local_today", lambda: date(2026, 2, 10))
    assert service.used_days(date(2026, 2, 1), date(2026, 2, 8), date(2026, 2, 4)) == 3
    assert service.used_days(date(2026, 2, 1), date(2026, 2, 8), date(2026, 2, 10)) == 8
    assert service.used_days(date(2026, 2, 1), date(2026, 2, 8), date(2026, 2, 1)) == 0
    with pytest.raises(HTTPException):
        service.calendar_days(date(2026, 2, 2), date(2026, 2, 1))
    with pytest.raises(HTTPException):
        service.used_days(date(2026, 2, 1), date(2026, 2, 8), date(2026, 2, 11))


@pytest.mark.parametrize("status,day,returned,expected", [
    ("pending", 2, None, (False, False)), ("approved", 1, None, (True, False)),
    ("approved", 3, None, (True, False)), ("approved", 4, None, (False, True)),
    ("completed", 4, date(2026, 1, 4), (False, False)), ("cancelled", 4, None, (False, False)),
])
def test_derived_status(status, day, returned, expected):
    row = SimpleNamespace(status=status, start_date=date(2026, 1, 1), end_date=date(2026, 1, 3), actual_return_date=returned)
    assert tuple(service.leave_flags(row, date(2026, 1, day)).values()) == expected


def test_timezone_boundary(monkeypatch):
    from datetime import datetime, timezone
    class Clock:
        @staticmethod
        def now(tz):
            return datetime(2026, 1, 1, 21, 30, tzinfo=timezone.utc).astimezone(tz)
    monkeypatch.setattr(service, "datetime", Clock)
    assert service.local_today() == date(2026, 1, 2)


@pytest.mark.parametrize("role", ["site_manager", "guard", "viewer", "manager", ""])
def test_roles_fail_closed(role):
    with pytest.raises(HTTPException) as exc:
        leaves.identity({"role": role})
    assert exc.value.status_code == 403


def test_self_approval_checks_both_requester_and_employee():
    user, employee = uuid4(), uuid4()
    row = SimpleNamespace(status="pending", requested_by=user, employee_id=employee)
    for actor, linked in [(user, None), (uuid4(), employee)]:
        with pytest.raises(HTTPException) as exc:
            leaves.check_decision(row, actor, linked)
        assert exc.value.status_code == 403


async def scenario(check):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    try:
        await run_scenario(engine, check)
    finally:
        await engine.dispose()


async def run_scenario(engine, check):
    tables = [Organization.__table__, User.__table__, Employee.__table__, EmployeeContract.__table__,
              EmployeeDocument.__table__, Client.__table__, Site.__table__, Zone.__table__, Region.__table__,
              UserZoneAssignment.__table__, EmployeeSiteAllocation.__table__, LeaveType.__table__,
              LeaveRequest.__table__, LeaveReliever.__table__, DailyLog.__table__,
              DailyLogAttendance.__table__, DailyLogIncident.__table__]
    async with engine.begin() as connection:
        await connection.run_sync(lambda sync: Base.metadata.create_all(sync, tables=tables))
    sessions = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    async with sessions() as db:
        org, foreign = uuid4(), uuid4()
        zone, other_zone, region, other_region, site, guard, reliever = [uuid4() for _ in range(7)]
        zm, hr, admin = [uuid4() for _ in range(3)]
        kind, sick = uuid4(), uuid4()
        today = service.local_today()
        db.add_all([
            Organization(id=org, org_id=org, name="Test", slug="leave-test"),
            Zone(id=zone, org_id=org, zone_name="Owned"), Zone(id=other_zone, org_id=org, zone_name="Other"),
            Region(id=region, org_id=org, zone_id=zone, region_name="Owned"),
            Region(id=other_region, org_id=org, zone_id=other_zone, region_name="Other"),
            User(id=zm, org_id=org, email="zm@test.local", first_name="Test", last_name="ZM", password_hash="unused", role="zone_manager"),
            User(id=hr, org_id=org, email="hr@test.local", first_name="Test", last_name="HR", password_hash="unused", role="hr"),
            User(id=admin, org_id=org, email="admin@test.local", first_name="Test", last_name="Admin", password_hash="unused", role="admin", employee_id=guard),
            UserZoneAssignment(org_id=org, user_id=zm, zone_id=zone, status="active", assigned_date=today),
            Site(id=site, org_id=org, client_id=uuid4(), site_id="S1", site_name="Test", region_id=region),
            Employee(id=guard, org_id=org, employee_id="G1", first_name="Guard", last_name="One", physical_address="Test",
                     region_id=region, current_site_id=site, availability_status="allocated"),
            Employee(id=reliever, org_id=org, employee_id="G2", first_name="Guard", last_name="Two", physical_address="Test", region_id=region),
            EmployeeSiteAllocation(org_id=org, employee_id=guard, site_id=site, start_date=today - timedelta(days=100)),
            EmployeeContract(org_id=org, employee_id=guard, contract_number="C1", start_date=today - timedelta(days=100), end_date=today),
            LeaveType(id=kind, org_id=org, name="Annual", days_allowed=1),
            LeaveType(id=sick, org_id=org, name="Sick", requires_document=True),
        ])
        await db.commit()
        token = {"org_id": str(org), "sub": str(zm), "role": "zone_manager"}
        async def get_db():
            try:
                yield db
            except Exception:
                await db.rollback()
                raise
        app = FastAPI()
        app.include_router(leaves.router, prefix="/api")
        app.include_router(allocations.router, prefix="/api")
        app.include_router(daily_logs.router, prefix="/api")
        app.dependency_overrides[leaves.get_db] = get_db
        app.dependency_overrides[leaves.get_token_data] = lambda: token
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            state = SimpleNamespace(**{k: v for k, v in locals().items() if k in (
                "org", "foreign", "zone", "other_zone", "region", "other_region", "site", "guard", "reliever", "zm", "hr", "admin", "kind", "sick", "today", "db", "token", "client")})
            await check(state)


def payload(s, **changes):
    values = dict(employee_id=str(s.guard), leave_type_id=str(s.kind), start_date=str(s.today),
                  end_date=str(s.today + timedelta(days=4)), reason="Family visit")
    values.update(changes)
    return values


def test_workflow_http_and_preserved_employment():
    async def check(s):
        res = await s.client.post("/api/leave-requests", json=payload(s))
        assert res.status_code == 201, res.text
        row = res.json()
        assert row["days"] == 5  # No entitlement enforcement even though configured allowance is 1.
        assert row["warnings"] == ["Leave extends past the current contract end date"]
        path = "/api/leave-requests/" + row["id"]
        assert (await s.client.post("/api/leave-requests", json=payload(s))).status_code == 400
        assert (await s.client.post(path + "/approve", json={})).status_code == 403
        s.token.update(sub=str(s.admin), role="admin")
        assert (await s.client.post(path + "/approve", json={})).status_code == 403  # Linked guard.
        s.token.update(sub=str(s.hr), role="hr")
        res = await s.client.post(path + "/approve", json={"decision_note": "Approved"})
        assert res.status_code == 200, res.text
        assert res.json()["on_leave"] is True
        assert (await service.employee_leave_flags(s.db, s.org, [s.guard]))[s.guard]["on_leave"]
        assert (await s.client.post(path + "/approve", json={})).status_code == 400
        res = await s.client.post(path + "/return", json={"actual_return_date": str(s.today)})
        assert res.status_code == 200, res.text
        assert res.json()["status"] == "completed" and res.json()["days"] == 0
        employee = (await s.db.execute(select(Employee).where(Employee.id == s.guard))).scalar_one()
        assert employee.employment_status == EmploymentStatus.ACTIVE
        assert employee.current_site_id == s.site and employee.availability_status == "allocated"
        contract = (await s.db.execute(select(EmployeeContract).where(EmployeeContract.employee_id == s.guard))).scalar_one()
        assert contract.status == "active"
    asyncio.run(scenario(check))


def test_scope_and_required_documents():
    async def check(s):
        assert (await s.client.post("/api/leave-requests", json=payload(s, leave_type_id=str(s.sick)))).status_code == 400
        assert (await s.client.post("/api/leave-requests", json=payload(s, document_url="https://other/document"))).status_code == 400
        doc = EmployeeDocument(org_id=s.org, employee_id=s.guard, document_type="other", gcs_path="employees/documents/test.pdf")
        s.db.add(doc)
        await s.db.commit()
        res = await s.client.post("/api/leave-requests", json=payload(s, leave_type_id=str(s.sick), document_url=doc.gcs_path))
        assert res.status_code == 201, res.text
        request_id = res.json()["id"]
        s.token["org_id"] = str(s.foreign)
        assert (await s.client.get("/api/leave-requests/" + request_id)).status_code == 404
        assert (await s.client.get("/api/leave-requests")).json()["total"] == 0
        s.token["org_id"] = str(s.org)
        employee = (await s.db.execute(select(Employee).where(Employee.id == s.guard))).scalar_one()
        employee.region_id = s.other_region
        await s.db.commit()
        assert (await s.client.get("/api/leave-requests/" + request_id)).status_code == 404
        assert (await s.client.get("/api/leave-requests")).json()["total"] == 0
    asyncio.run(scenario(check))


def test_relief_reservations_roster_and_expiry():
    async def check(s):
        created = await s.client.post("/api/leave-requests", json=payload(s))
        path = "/api/leave-requests/" + created.json()["id"]
        cover = dict(reliever_employee_id=str(s.reliever), site_id=str(s.site), start_date=str(s.today), end_date=str(s.today + timedelta(days=4)))
        result = await s.client.post(path + "/relievers", json=cover)
        assert result.status_code == 201, result.text
        assert (await s.client.post(path + "/relievers", json=cover)).status_code == 400
        assert (await s.client.post("/api/leave-requests", json=payload(s, employee_id=str(s.reliever)))).status_code == 400
        assert await service.duty_roster_ids(s.db, s.org, s.site, s.today) == {s.guard}  # Pending cover not on duty.
        s.token.update(sub=str(s.hr), role="hr")
        result = await s.client.post(path + "/approve", json={})
        assert result.status_code == 200, result.text
        assert await service.duty_roster_ids(s.db, s.org, s.site, s.today) == {s.reliever}
        assert await service.duty_roster_ids(s.db, s.org, s.site, s.today + timedelta(days=5)) == {s.guard}
        result = await s.client.post(path + "/return", json={"actual_return_date": str(s.today)})
        assert result.status_code == 200, result.text
        assert await service.duty_roster_ids(s.db, s.org, s.site, s.today) == {s.guard}
    asyncio.run(scenario(check))


def test_relief_wrong_region_and_allocated_guard():
    async def check(s):
        created = await s.client.post("/api/leave-requests", json=payload(s))
        path = "/api/leave-requests/" + created.json()["id"] + "/relievers"
        body = dict(reliever_employee_id=str(s.reliever), site_id=str(s.site), start_date=str(s.today), end_date=str(s.today))
        s.token.update(sub=str(s.hr), role="hr")
        employee = (await s.db.execute(select(Employee).where(Employee.id == s.reliever))).scalar_one()
        employee.region_id = s.other_region
        await s.db.commit()
        assert (await s.client.post(path, json=body)).status_code == 400
        employee = (await s.db.execute(select(Employee).where(Employee.id == s.reliever))).scalar_one()
        employee.region_id = s.region
        s.db.add(EmployeeSiteAllocation(org_id=s.org, employee_id=s.reliever, site_id=s.site, start_date=s.today))
        await s.db.commit()
        assert (await s.client.post(path, json=body)).status_code == 400
    asyncio.run(scenario(check))


def test_offboarding_cancels_only_future_leave():
    async def check(s):
        result = await s.client.post("/api/leave-requests", json=payload(s, start_date=str(s.today + timedelta(days=1))))
        assert result.status_code == 201
        request_id = result.json()["id"]
        await service.cancel_future_leave(s.db, s.org, s.guard, s.today, s.hr)
        await s.db.commit()
        result = await s.client.get("/api/leave-requests/" + request_id)
        assert result.json()["status"] == "cancelled"
        assert result.json()["decision_note"] == "Cancelled on offboarding"
    asyncio.run(scenario(check))


def test_rejection_cancellation_and_inactive_types():
    async def check(s):
        created = await s.client.post("/api/leave-requests", json=payload(s))
        path = "/api/leave-requests/" + created.json()["id"]
        s.token.update(sub=str(s.hr), role="hr")
        assert (await s.client.post(path + "/reject", json={"decision_note": "Reschedule"})).json()["status"] == "rejected"
        assert (await s.client.post(path + "/approve", json={})).status_code == 400
        s.token.update(sub=str(s.zm), role="zone_manager")
        created = await s.client.post("/api/leave-requests", json=payload(s))
        path = "/api/leave-requests/" + created.json()["id"]
        assert (await s.client.post(path + "/cancel", json={})).json()["status"] == "cancelled"
        s.token.update(sub=str(s.hr), role="hr")
        created = await s.client.post("/api/leave-types", json={"name": "Inactive", "active": False})
        assert created.status_code == 201
        assert (await s.client.post("/api/leave-requests", json=payload(s, leave_type_id=created.json()["id"]))).status_code == 400
    asyncio.run(scenario(check))


def test_allocation_and_attendance_integrations():
    async def check(s):
        created = await s.client.post("/api/leave-requests", json=payload(s))
        path = "/api/leave-requests/" + created.json()["id"]
        cover = dict(reliever_employee_id=str(s.reliever), site_id=str(s.site), start_date=str(s.today), end_date=str(s.today + timedelta(days=4)))
        assert (await s.client.post(path + "/relievers", json=cover)).status_code == 201
        available = await s.client.get("/api/allocations/available-guards", params={"start_date": str(s.today), "end_date": str(s.today + timedelta(days=4))})
        assert available.status_code == 200, available.text
        assert available.json() == []
        allocate = await s.client.post(f"/api/allocations/sites/{s.site}/allocate", json={"employee_id": str(s.reliever), "start_date": str(s.today)})
        assert allocate.status_code == 400
        assert "relief cover" in allocate.json()["detail"]
        other = uuid4()
        s.db.add(Site(id=other, org_id=s.org, client_id=uuid4(), site_id="S2", site_name="Other", region_id=s.region))
        await s.db.commit()
        transfer = await s.client.post(f"/api/allocations/employees/{s.guard}/transfer", json={"to_site_id": str(other), "transfer_date": str(s.today), "reason": "Move"})
        assert transfer.status_code == 400
        assert "leave" in transfer.json()["detail"]
        s.token.update(sub=str(s.hr), role="hr")
        assert (await s.client.post(path + "/approve", json={})).status_code == 200
        roster = await s.client.get(f"/api/allocations/sites/{s.site}/duty-roster", params={"on_date": str(s.today)})
        assert roster.status_code == 200, roster.text
        assert [r["id"] for r in roster.json()] == [str(s.reliever)]
        body = dict(site_id=str(s.site), log_date=str(s.today), shift_being_submitted="morning", attendance=[{"employee_id": str(s.guard)}])
        assert (await s.client.post("/api/daily-logs", json=body)).status_code == 400
        body["attendance"] = []
        log = await s.client.post("/api/daily-logs", json=body)
        assert log.status_code == 201, log.text
        assert [r["employee_id"] for r in log.json()["attendance"]] == [str(s.reliever)]
    asyncio.run(scenario(check))


def test_away_filter_includes_overdue_and_excludes_returned_or_future():
    async def check(s):
        rows = [
            ("approved", -2, 2, None, True),     # on leave today
            ("approved", -5, -1, None, True),    # overdue return
            ("approved", 1, 3, None, False),     # starts tomorrow
            ("pending", -1, 1, None, False),
            ("completed", -5, -1, -1, False),    # returned
        ]
        expected = set()
        for status, start, end, returned, away in rows:
            employee = uuid4()
            s.db.add(Employee(id=employee, org_id=s.org, employee_id=f"A{len(expected)}{start}{end}", first_name="Away",
                              last_name=status, physical_address="Test", region_id=s.region))
            s.db.add(LeaveRequest(org_id=s.org, employee_id=employee, leave_type_id=s.kind, status=status,
                                  start_date=s.today + timedelta(days=start), end_date=s.today + timedelta(days=end),
                                  days=1, reason="Test", requested_by=s.hr,
                                  actual_return_date=s.today + timedelta(days=returned) if returned is not None else None))
            if away:
                expected.add(employee)
        # Another organisation's approved leave must never leak into this filter.
        s.db.add(LeaveRequest(org_id=s.foreign, employee_id=uuid4(), leave_type_id=s.kind, status="approved",
                              start_date=s.today, end_date=s.today, days=1, reason="Test", requested_by=s.hr))
        await s.db.commit()
        found = set((await s.db.execute(service.away_employee_ids(s.org, s.today))).scalars().all())
        assert found == expected
    asyncio.run(scenario(check))
