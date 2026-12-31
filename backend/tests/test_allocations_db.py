"""Guard allocation rules over HTTP against the disposable local PostgreSQL only.

Each test runs inside one connection-level transaction that is rolled back at the end.
end_date is the last day at a site (inclusive); a new allocation may start on that handover day.
"""
import asyncio
import os
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import urlparse
from uuid import uuid4

import pytest

pytestmark = pytest.mark.skipif(
    urlparse(os.getenv("DATABASE_URL", "")).hostname not in {"localhost", "127.0.0.1"},
    reason="requires disposable local PostgreSQL",
)


def day(offset):
    from services.leave_service import local_today
    return local_today() + timedelta(days=offset)


def run(check):
    asyncio.run(_scenario(check))


async def _scenario(check):
    from fastapi import FastAPI
    from httpx import ASGITransport, AsyncClient
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from db.base import Base  # noqa: F401  Register relationship targets.
    from db.dependencies import get_db
    from models.auth import User
    from models.client import Client
    from models.employee import Employee
    from models.leave import LeaveType
    from models.organization import Organization
    from models.site import Site
    from models.user_zone_assignment import UserZoneAssignment
    from models.zone import Region, Zone
    from routers import allocations, employees, leaves, sites
    from utils.auth import get_token_data

    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.connect() as connection:
            transaction = await connection.begin()

            def session():
                return AsyncSession(bind=connection, expire_on_commit=False, autoflush=False,
                                    join_transaction_mode="create_savepoint")

            async def override_db():
                async with session() as db:
                    try:
                        yield db
                        await db.commit()
                    except Exception:
                        await db.rollback()
                        raise

            try:
                ids = {k: uuid4() for k in ("org", "zone", "other_zone", "region", "other_region", "client_row",
                                            "a", "b", "c", "far", "guard", "guard2", "kind", "admin", "hr", "zm")}
                s = SimpleNamespace(**ids, connection=connection, session=session)
                async with session() as db:
                    db.add(Organization(id=s.org, org_id=s.org, name="Alloc test", slug=f"alloc-{s.org}"))
                    db.add_all([Zone(id=s.zone, org_id=s.org, zone_name="Owned"), Zone(id=s.other_zone, org_id=s.org, zone_name="Other")])
                    db.add(Client(id=s.client_row, org_id=s.org, client_id="AL1", client_name="Client"))
                    for key, role in (("admin", "admin"), ("hr", "hr"), ("zm", "zone_manager")):
                        db.add(User(id=ids[key], org_id=s.org, email=f"{key}-{s.org}@test.local", first_name="T",
                                    last_name=key, password_hash="unused", role=role))
                    await db.flush()
                    db.add_all([Region(id=s.region, org_id=s.org, zone_id=s.zone, region_name="Owned"),
                                Region(id=s.other_region, org_id=s.org, zone_id=s.other_zone, region_name="Other"),
                                UserZoneAssignment(org_id=s.org, user_id=s.zm, zone_id=s.zone, status="active", assigned_date=day(-1)),
                                LeaveType(id=s.kind, org_id=s.org, name="Annual")])
                    await db.flush()
                    for key in ("a", "b", "c", "far"):
                        db.add(Site(id=ids[key], org_id=s.org, client_id=s.client_row, site_id=f"S-{key}", site_name=f"Site {key}",
                                    region_id=s.other_region if key == "far" else s.region))
                    for key in ("guard", "guard2"):
                        db.add(Employee(id=ids[key], org_id=s.org, employee_id=f"AL-{key}", first_name=key, last_name="Test",
                                        physical_address="Test", phone_1="0712345678", region_id=s.region))
                    await db.commit()

                app = FastAPI()
                for module in (allocations, employees, leaves, sites):
                    app.include_router(module.router, prefix="/api")
                s.token = {"org_id": str(s.org), "sub": str(s.hr), "role": "hr"}
                app.dependency_overrides[get_db] = override_db
                app.dependency_overrides[get_token_data] = lambda: s.token
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                    async def call(method, path, expected=200, **kwargs):
                        response = await client.request(method, "/api" + path, **kwargs)
                        assert response.status_code == expected, (method, path, response.status_code, response.text)
                        return response.json()

                    s.call = call
                    await check(s)
            finally:
                await transaction.rollback()
    finally:
        await engine.dispose()


# ---------- helpers ----------

def allocate(s, site, start=0, expected=200, guard=None):
    return s.call("POST", f"/allocations/sites/{site}/allocate", expected,
                  json={"employee_id": str(guard or s.guard), "start_date": str(day(start))})


def transfer(s, site, on=0, expected=200, guard=None):
    return s.call("POST", f"/allocations/employees/{guard or s.guard}/transfer", expected,
                  json={"to_site_id": str(site), "transfer_date": str(day(on)), "reason": "Move"})


def remove(s, site, expected=200, guard=None, **params):
    return s.call("DELETE", f"/allocations/sites/{site}/allocations/{guard or s.guard}", expected, params=params)


async def picker(s, **params):
    return {g["id"] for g in await s.call("GET", "/allocations/available-guards", params=params)}


async def roster(s, site, offset=0):
    rows = await s.call("GET", f"/allocations/sites/{site}/duty-roster", params={"on_date": str(day(offset))})
    return {r["id"] for r in rows}


async def guards(s, site):
    return {r["employee_id"] for r in await s.call("GET", f"/allocations/sites/{site}/guards")}


async def employee(s, guard=None):
    from models.employee import Employee
    async with s.session() as db:
        return await db.get(Employee, guard or s.guard)


async def rows(s, guard=None):
    """(site, start, end, status), oldest first."""
    history = await s.call("GET", f"/allocations/employees/{guard or s.guard}/history")
    return [(r["site_id"], r["start_date"], r["end_date"], r["status"])
            for r in sorted(history, key=lambda r: (r["start_date"], r["created_at"], r["status"] == "active"))]


async def add_leave(s, start, end, guard=None, status="approved", cover_site=None, reliever=None):
    from models.leave import LeaveReliever, LeaveRequest
    async with s.session() as db:
        request = LeaveRequest(org_id=s.org, employee_id=guard or s.guard, leave_type_id=s.kind, status=status,
                               start_date=day(start), end_date=day(end), days=end - start + 1, reason="Test", requested_by=s.hr)
        db.add(request)
        await db.flush()
        if cover_site:
            db.add(LeaveReliever(org_id=s.org, leave_request_id=request.id, reliever_employee_id=reliever or s.guard2,
                                 site_id=cover_site, start_date=day(start), end_date=day(end)))
        await db.commit()


async def update(s, model, row_id, **values):
    async with s.session() as db:
        row = await db.get(model, row_id)
        for key, value in values.items():
            setattr(row, key, value)
        await db.commit()


async def make_double_active(s):
    """Legacy corruption: only possible without the unique index (the DROP is rolled back)."""
    from sqlalchemy import text
    from models.allocation import EmployeeSiteAllocation
    await s.connection.execute(text("DROP INDEX IF EXISTS uq_esa_one_active_per_employee"))
    async with s.session() as db:
        for site in (s.a, s.b):
            db.add(EmployeeSiteAllocation(org_id=s.org, employee_id=s.guard, site_id=site, start_date=day(-5), status="active"))
        await db.commit()


def move_clock(monkeypatch, days):
    """Pretend `days` have passed."""
    from routers import allocations
    from services import leave_service
    real = leave_service.local_today()
    later = lambda: real + timedelta(days=days)  # noqa: E731
    monkeypatch.setattr(leave_service, "local_today", later)
    monkeypatch.setattr(allocations, "local_today", later)
    return real


# ---------- 1-3: availability, picker and leave ----------

def test_same_day_reassign_after_removal():
    async def check(s):
        await allocate(s, s.a, -10)
        await remove(s, s.a)
        assert (await rows(s))[0][2:] == (str(day(0)), "ended")
        assert (await employee(s)).current_site_id is None
        assert str(s.guard) in await picker(s)
        await allocate(s, s.b, -1, expected=400)  # Still at A yesterday and today.
        await allocate(s, s.b, 0)
        emp = await employee(s)
        assert emp.current_site_id == s.b and emp.availability_status == "allocated"
        assert await guards(s, s.a) == set() and await guards(s, s.b) == {str(s.guard)}
    run(check)


def test_picker_matches_allocate():
    async def check(s):
        from models.employee import Employee
        extra = {}
        async with s.session() as db:
            for name in ("allocated", "future", "ends_today", "ends_later", "on_leave", "future_leave", "reliever", "resigned", "staff"):
                extra[name] = uuid4()
                db.add(Employee(id=extra[name], org_id=s.org, employee_id=f"P-{name}", first_name=name, last_name="Test",
                                physical_address="Test", region_id=s.region,
                                employment_status="resigned" if name == "resigned" else "active",
                                employee_type="staff" if name == "staff" else "guard"))
            await db.commit()
        await allocate(s, s.a, -5, guard=extra["allocated"])
        await allocate(s, s.a, 20, guard=extra["future"])
        for name, last in (("ends_today", 0), ("ends_later", 3)):
            await allocate(s, s.a, -5, guard=extra[name])
            await remove(s, s.a, guard=extra[name], end_date=str(day(last)))
        await add_leave(s, -1, 1, guard=extra["on_leave"])
        await add_leave(s, 5, 9, guard=extra["future_leave"])
        await add_leave(s, 30, 31, guard=extra["allocated"], cover_site=s.a, reliever=extra["reliever"])
        # The stored flag must not decide: rows do.
        await update(s, Employee, s.guard2, availability_status="allocated")
        for start in (0, 3, 25):
            shown = await picker(s, start_date=str(day(start)))
            for name, guard in {**extra, "guard": s.guard, "guard2": s.guard2}.items():
                async with s.connection.begin_nested() as attempt:
                    try:
                        await allocate(s, s.b, start, guard=guard)
                        accepted = True
                    except AssertionError as error:
                        assert "400" in str(error), error
                        accepted = False
                    await attempt.rollback()
                assert (str(guard) in shown) == accepted, (start, name, accepted)
        today = await picker(s)
        assert today >= {str(extra["ends_today"]), str(extra["future_leave"]), str(s.guard2)}
        assert not today & {str(extra[n]) for n in ("allocated", "future", "ends_later", "on_leave", "reliever", "resigned", "staff")}
        # A bounded window is a relief-cover search: leave anywhere in it excludes the guard.
        assert str(extra["future_leave"]) not in await picker(s, start_date=str(day(0)), end_date=str(day(6)))
    run(check)


def test_future_leave_allowed_and_current_leave_blocked():
    async def check(s):
        await add_leave(s, 5, 9)
        await allocate(s, s.a, 0)
        await transfer(s, s.b, 1)  # Leave without cover never blocks a transfer.
        await add_leave(s, 0, 2, guard=s.guard2)
        assert "leave" in (await allocate(s, s.a, 0, expected=400, guard=s.guard2))["detail"]
        await allocate(s, s.a, 3, guard=s.guard2)
    run(check)


def test_transfer_blocked_by_cover_at_old_site_only():
    async def check(s):
        await allocate(s, s.a, -5)
        await add_leave(s, 5, 9, cover_site=s.a)
        detail = (await transfer(s, s.b, 1, expected=400))["detail"]
        assert "relief cover" in detail and "Site a" in detail
        await transfer(s, s.b, 10)  # After the covered dates.
        # The reliever's own reservation still blocks overlapping dates.
        assert "relief cover" in (await allocate(s, s.c, 0, expected=400, guard=s.guard2))["detail"]
        await allocate(s, s.c, 10, guard=s.guard2)
    run(check)


# ---------- 4: allocate validation ----------

def test_allocate_rejects_pending_deactivation_and_inactive_guard():
    async def check(s):
        from models.employee import Employee
        from models.site import Site
        await update(s, Site, s.a, deactivation_status="pending_approval")
        assert "deactivation" in (await allocate(s, s.a, expected=400))["detail"]
        await update(s, Employee, s.guard, employment_status="resigned")
        assert (await allocate(s, s.b, expected=400))["detail"] == "Only active guards can be allocated"
    run(check)


# ---------- 5: transfer ----------

def test_transfer_dates_and_rosters():
    async def check(s):
        await transfer(s, s.b, expected=400)  # Not allocated.
        await allocate(s, s.a, -5)
        await transfer(s, s.a, expected=400)
        await transfer(s, s.b, -6, expected=400)
        await transfer(s, s.b, 0)
        assert await rows(s) == [(str(s.a), str(day(-5)), str(day(-1)), "ended"), (str(s.b), str(day(0)), None, "active")]
        assert await roster(s, s.a, 0) == set() and await roster(s, s.b, 0) == {str(s.guard)}
        assert await roster(s, s.a, -1) == {str(s.guard)} and await roster(s, s.b, -1) == set()
        await transfer(s, s.c, 0)  # Same day as the start: B never happened.
        assert (await rows(s))[1:] == [(str(s.b), str(day(0)), str(day(-1)), "cancelled"), (str(s.c), str(day(0)), None, "active")]
        assert await roster(s, s.b, 0) == set() and await roster(s, s.c, 0) == {str(s.guard)}
        assert (await employee(s)).current_site_id == s.c
    run(check)


def test_transfer_rejects_deactivated_or_pending_destination():
    async def check(s):
        from models.site import Site
        await allocate(s, s.a, -5)
        await update(s, Site, s.b, deactivation_status="pending_approval")
        assert "pending deactivation" in (await transfer(s, s.b, expected=400))["detail"]
        await update(s, Site, s.b, status="inactive", deactivation_status="approved")
        assert (await transfer(s, s.b, expected=400))["detail"] == "Destination site must be active"
        assert (await employee(s)).current_site_id == s.a and len(await rows(s)) == 1
        # Moving a guard out of a site awaiting deactivation is still allowed.
        await update(s, Site, s.a, deactivation_status="pending_approval")
        await transfer(s, s.c)
    run(check)


def test_double_active_is_reported_and_repairable():
    async def check(s):
        await make_double_active(s)
        assert (await transfer(s, s.c, expected=409))["detail"] == "Allocation data conflict"
        assert len([r for r in await rows(s) if r[3] == "active"]) == 2  # Nothing changed.
        await remove(s, s.b)
        assert (await employee(s)).current_site_id == s.a  # The other allocation still counts.
        await transfer(s, s.c)
    run(check)


# ---------- 6: deallocate ----------

def test_deallocate_wrong_site_roles_and_end_date():
    async def check(s):
        await allocate(s, s.a, -5)
        await remove(s, s.b, 404)
        emp = await employee(s)
        assert emp.current_site_id == s.a and emp.availability_status == "allocated"
        for role in ("site_manager", "accountant"):
            s.token.update(role=role)
            await remove(s, s.a, 403)
        s.token.update(sub=str(s.zm), role="zone_manager")
        await remove(s, s.far, 403)
        await transfer(s, s.far, 0, expected=403)
        await remove(s, s.a, 400, end_date=str(day(-6)))
        await remove(s, s.a, end_date=str(day(-2)))
        assert (await rows(s))[0][2:] == (str(day(-2)), "ended")
        assert (await employee(s)).availability_status == "available"
        await allocate(s, s.b, -2)
        await remove(s, s.a, 404)
        assert (await employee(s)).current_site_id == s.b
    run(check)


# ---------- 7: future-dated changes ----------

def test_future_allocation_starts_on_its_date(monkeypatch):
    async def check(s):
        from services.leave_service import apply_due_allocations
        await allocate(s, s.a, 3)
        emp = await employee(s)
        assert emp.current_site_id is None and emp.availability_status == "available"
        assert await guards(s, s.a) == set()
        await allocate(s, s.b, 0, expected=400)
        shown = await s.call("GET", f"/employees/{s.guard}")
        assert shown["current_site_name"] is None and shown["availability_status"] == "available"
        move_clock(monkeypatch, 3)
        assert await guards(s, s.a) == {str(s.guard)}
        shown = await s.call("GET", f"/employees/{s.guard}")
        assert shown["current_site_name"] == "Site a" and shown["availability_status"] == "allocated"
        async with s.session() as db:
            assert await apply_due_allocations(db, s.org) == 1
            await db.commit()
        assert (await employee(s)).current_site_id == s.a
    run(check)


def test_future_transfer_and_removal(monkeypatch):
    async def check(s):
        from services.leave_service import apply_due_allocations
        await allocate(s, s.a, -5)
        await allocate(s, s.a, -5, guard=s.guard2)
        await transfer(s, s.b, 4)
        await remove(s, s.a, guard=s.guard2, end_date=str(day(3)))
        for guard in (s.guard, s.guard2):
            assert (await employee(s, guard)).current_site_id == s.a
        both = {str(s.guard), str(s.guard2)}
        with monkeypatch.context() as patch:
            move_clock(patch, 3)  # Last day at A, inclusive.
            assert await guards(s, s.a) == both and await guards(s, s.b) == set()
            async with s.session() as db:
                assert await apply_due_allocations(db, s.org) == 0
        with monkeypatch.context() as patch:
            move_clock(patch, 4)
            assert await guards(s, s.a) == set() and await guards(s, s.b) == {str(s.guard)}
            async with s.session() as db:
                assert await apply_due_allocations(db, s.org) == 2
                await db.commit()
        assert (await employee(s)).current_site_id == s.b
        moved = await employee(s, s.guard2)
        assert moved.current_site_id is None and moved.availability_status == "available"
    run(check)


def test_removing_an_allocation_that_has_not_started_cancels_it():
    async def check(s):
        await allocate(s, s.a, 5)
        await remove(s, s.a)
        assert (await rows(s))[0][3] == "cancelled"
        await allocate(s, s.b, 0)
    run(check)


def test_due_changes_never_repair_old_data():
    async def check(s):
        from models.allocation import EmployeeSiteAllocation
        from services.leave_service import apply_due_allocations
        async with s.session() as db:
            db.add(EmployeeSiteAllocation(org_id=s.org, employee_id=s.guard, site_id=s.a, start_date=day(-5), status="active",
                                          created_at=datetime.now(timezone.utc)))
            await db.commit()
        async with s.session() as db:
            assert await apply_due_allocations(db, s.org) == 0
    run(check)


def test_offboarding_and_site_deactivation_with_scheduled_rows():
    async def check(s):
        from models.site import Site
        await allocate(s, s.a, -5)
        await transfer(s, s.b, 4)
        # Closing the destination cancels the scheduled move; the guard still works at A.
        s.token.update(sub=str(s.admin), role="admin")
        await update(s, Site, s.b, deactivation_status="pending_approval")
        await s.call("POST", f"/sites/{s.b}/approve-deactivation")
        assert (await rows(s))[-1][3] == "cancelled"
        assert (await employee(s)).current_site_id == s.a
        await allocate(s, s.c, 3)
        await s.call("POST", f"/employees/{s.guard}/offboard", json={"departure_reason": "resigned", "last_working_date": str(day(0))})
        result = {(r[0], r[3]): r[2] for r in await rows(s)}
        assert result[(str(s.a), "ended")] == str(day(0))
        assert (str(s.c), "cancelled") in result
        assert not any(r[3] == "active" for r in await rows(s))
        assert (await employee(s)).current_site_id is None
    run(check)


def test_site_guards_can_include_upcoming():
    async def check(s):
        await allocate(s, s.a, -5)
        await transfer(s, s.b, 4)
        path = f"/allocations/sites/{s.b}/guards"
        assert await s.call("GET", path) == []
        listed = await s.call("GET", path, params={"include_upcoming": True})
        assert [(r["employee_id"], r["start_date"]) for r in listed] == [(str(s.guard), str(day(4)))]
        assert len(await s.call("GET", f"/allocations/sites/{s.a}/guards", params={"include_upcoming": True})) == 1
        s.token.update(role="site_manager")
        assert await s.call("GET", path, params={"include_upcoming": True}) == []
        s.token.update(role="hr")
        await remove(s, s.b)  # Cancelled before it started.
        assert await s.call("GET", path, params={"include_upcoming": True}) == []
    run(check)


# ---------- 8: database constraint ----------

def test_unique_index_allows_one_active_row():
    async def check(s):
        from sqlalchemy.exc import IntegrityError
        from models.allocation import EmployeeSiteAllocation
        await allocate(s, s.a, -5)
        async with s.session() as db:
            db.add(EmployeeSiteAllocation(org_id=s.org, employee_id=s.guard, site_id=s.b, start_date=day(0), status="active"))
            with pytest.raises(IntegrityError):
                await db.commit()
    run(check)


def test_migration_stops_and_reports_double_active_rows():
    async def check(s):
        import importlib.util
        from pathlib import Path
        from alembic.migration import MigrationContext
        from alembic.operations import Operations
        path = next((Path(__file__).parents[1] / "alembic" / "versions").glob("f3a6c8e1b5d9_*.py"))
        spec = importlib.util.spec_from_file_location("one_active_allocation", path)
        migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migration)

        def upgrade(connection):
            with Operations.context(MigrationContext.configure(connection)):
                migration.upgrade()

        await make_double_active(s)
        with pytest.raises(RuntimeError, match="AL-guard: 2 active"):
            await s.connection.run_sync(upgrade)
        assert len([r for r in await rows(s) if r[3] == "active"]) == 2  # Reported, not repaired.
        await remove(s, s.b)
        await s.connection.run_sync(upgrade)
    run(check)
