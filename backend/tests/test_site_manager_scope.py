"""HTTP authorization regression against disposable local PostgreSQL only.

Every fixture and HTTP commit is contained in a transaction rolled back at the end.
"""
import asyncio
import os
from datetime import date
from uuid import uuid4
import pytest


@pytest.mark.skipif("localhost" not in os.getenv("DATABASE_URL", "") and "127.0.0.1" not in os.getenv("DATABASE_URL", ""), reason="requires local test database")
def test_site_manager_http_flow():
    asyncio.run(_flow())


async def _flow():
    import httpx
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import AsyncSession
    from db.session import engine
    from db.dependencies import get_db
    from server import app
    from models.auth import User
    from models.organization import Organization
    from models.client import Client
    from models.site import Site
    from models.employee import Employee
    from models.allocation import EmployeeSiteAllocation
    from models.enums import UserRole, EmploymentStatus
    from models.zone import Zone, Region
    from models.user_zone_assignment import UserZoneAssignment
    from middleware.site_scope import get_user_site_ids
    from utils.auth import create_access_token, hash_password

    async with engine.connect() as connection:
        transaction = await connection.begin()
        db = AsyncSession(bind=connection, expire_on_commit=False, autoflush=False, join_transaction_mode="create_savepoint")
        async def override_db():
            async with AsyncSession(bind=connection, expire_on_commit=False, autoflush=False,
                                    join_transaction_mode="create_savepoint") as request_db:
                try:
                    yield request_db
                    await request_db.commit()
                except Exception:
                    await request_db.rollback()
                    raise
        app.dependency_overrides[get_db] = override_db
        try:
            org_id, foreign_org = uuid4(), uuid4()
            db.add(Organization(id=org_id, org_id=org_id, name="Scope test", slug=f"scope-{org_id}"))
            admin = User(org_id=org_id, email=f"admin-{org_id}@example.com", password_hash=hash_password("ScopeTest123!"), first_name="Test", last_name="Admin", role=UserRole.ADMIN)
            hr = User(org_id=org_id, email=f"hr-{org_id}@example.com", password_hash="unused", first_name="Test", last_name="HR", role=UserRole.HR)
            zm = User(org_id=org_id, email=f"zm-{org_id}@example.com", password_hash="unused", first_name="Test", last_name="ZM", role=UserRole.ZONE_MANAGER)
            db.add_all([admin, hr, zm])
            zone = Zone(org_id=org_id, zone_name="Test zone")
            db.add(zone)
            await db.flush()
            region = Region(org_id=org_id, zone_id=zone.id, region_name="Test region")
            db.add(region)
            clients = [Client(org_id=org_id, client_id=f"TEST{i}", client_name=f"Client {i}") for i in range(2)]
            foreign_client = Client(org_id=foreign_org, client_id="FOREIGN", client_name="Foreign")
            db.add_all([*clients, foreign_client])
            await db.flush()
            a = Site(org_id=org_id, client_id=clients[0].id, site_id="TESTA", site_name="Site A", region_id=region.id)
            b = Site(org_id=org_id, client_id=clients[1].id, site_id="TESTB", site_name="Site B")
            foreign = Site(org_id=foreign_org, client_id=foreign_client.id, site_id="FOREIGN", site_name="Foreign")
            db.add_all([a, b, foreign])
            db.add(UserZoneAssignment(org_id=org_id, user_id=zm.id, zone_id=zone.id, assigned_date=date.today(), status="active"))
            await db.flush()
            staff = []
            for site, status in [(a, EmploymentStatus.ACTIVE), (a, EmploymentStatus.REHIRED), (b, EmploymentStatus.ACTIVE), (a, EmploymentStatus.RESIGNED), (a, EmploymentStatus.TERMINATED), (a, EmploymentStatus.ON_LEAVE)]:
                employee = Employee(org_id=org_id, employee_id=f"TEST{len(staff)}", first_name=f"Guard{len(staff)}", last_name="Test", physical_address="Test address", phone_1="0712345678", employment_status=status, current_site_id=site.id, region_id=site.region_id)
                staff.append(employee)
                db.add(employee)
            await db.flush()
            for employee in staff:
                db.add(EmployeeSiteAllocation(org_id=org_id, site_id=employee.current_site_id, employee_id=employee.id, start_date=date.today(), status="active"))
            await db.commit()

            def headers(user):
                return {"Authorization": "Bearer " + create_access_token({"sub": str(user.id), "org_id": str(org_id), "role": user.role.value})}
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                async def call(method, path, expected=200, auth=None, **kwargs):
                    response = await client.request(method, "/api" + path, headers=auth or manager_headers, **kwargs)
                    assert response.status_code == expected, (method, path, response.status_code, response.text)
                    return response.json()

                manager_headers = headers(admin)
                created = await call("POST", "/users", 201, json={"email": f"site-{org_id}@example.com", "password": "ScopeTest123!", "first_name": "Site", "last_name": "Manager", "role": "site_manager"})
                manager_id = created["id"]
                assignment_path = f"/settings/users/{manager_id}/sites"
                login = await call("POST", "/auth/login", json={"email": created["email"], "password": "ScopeTest123!"})
                manager_headers = {"Authorization": "Bearer " + login["access_token"]}
                assert (await call("GET", "/sites"))["sites"] == []
                assert (await call("GET", "/employees"))["employees"] == []
                assert await get_user_site_ids(admin.id, db) is None
                await db.commit()
                await call("PATCH", assignment_path, auth=headers(admin), json={"site_ids": [str(a.id), str(a.id)]})
                assert len(await call("GET", assignment_path, auth=headers(admin))) == 1
                assert {x["id"] for x in (await call("GET", "/sites"))["sites"]} == {str(a.id)}
                employees = await call("GET", "/employees")
                assert {x["id"] for x in employees["employees"]} == {str(staff[0].id), str(staff[1].id)}
                assert employees["counts"]["total_active"] == 2
                assert employees["counts"]["former_total"] is None
                assert (await call("GET", "/employees?status_filter=resigned"))["employees"] == []
                assert (await call("GET", "/employees?status_filter=on_leave"))["employees"] == []
                assert len(await call("GET", f"/allocations/sites/{a.id}/guards")) == 2
                assert {x["id"] for x in (await call("GET", "/clients"))["clients"]} == {str(clients[0].id)}
                for path in ["/employees/inactive", "/employees?include_inactive=true", f"/employees/{staff[3].id}", f"/employees/{staff[4].id}/contracts", f"/employees/{staff[2].id}", f"/sites/{b.id}", f"/clients/{clients[1].id}", "/payroll", "/invoices", "/invoices/payments", "/reports/contract-expiry", "/users", "/allocations/available-guards"]:
                    await call("GET", path, 403)
                for method, path in [("PUT", f"/employees/{staff[0].id}"), ("POST", "/employees"), ("DELETE", f"/employees/{staff[0].id}"), ("POST", f"/employees/{staff[0].id}/offboard"), ("PUT", f"/sites/{a.id}"), ("POST", f"/sites/{a.id}/request-deactivation"), ("POST", f"/allocations/sites/{a.id}/allocate"), ("POST", f"/allocations/employees/{staff[0].id}/transfer"), ("DELETE", f"/allocations/sites/{a.id}/allocations/{staff[0].id}"), ("PATCH", assignment_path), ("POST", f"/sites/{a.id}/allocate"), ("POST", f"/employees/{staff[0].id}/transfer"), ("DELETE", f"/sites/{a.id}/allocations/{uuid4()}")]:
                    await call(method, path, 403, json={})
                log_body = {"site_id": str(a.id), "log_date": str(date.today()), "shift_being_submitted": "morning", "attendance": [{"employee_id": str(staff[0].id)}]}
                log = await call("POST", "/daily-logs", 201, json=log_body)
                await call("POST", "/daily-logs", 403, json={**log_body, "site_id": str(b.id)})
                await call("POST", "/daily-logs", 403, json={**log_body, "attendance": [{"employee_id": str(staff[2].id)}]})
                event_body = {"site_id": str(a.id), "title": "Inspection", "description": "Routine inspection", "event_date": str(date.today())}
                await call("POST", "/events", 201, json=event_body)
                await call("POST", "/events", 403, json={**event_body, "site_id": str(b.id)})
                other_log = await call("POST", "/daily-logs", 201, auth=headers(hr), json={**log_body, "site_id": str(b.id), "attendance": [{"employee_id": str(staff[2].id)}]})
                other_event = await call("POST", "/events", 201, auth=headers(hr), json={**event_body, "site_id": str(b.id)})
                await call("GET", f"/daily-logs/{other_log['id']}", 403)
                await call("GET", f"/events/{other_event['id']}", 404)
                assert len((await call("GET", "/daily-logs"))["data"]) == 1
                assert len((await call("GET", "/events"))["events"]) == 1
                await call("PATCH", assignment_path, 404, auth=headers(admin), json={"site_ids": [str(foreign.id)]})
                assert len(await call("GET", assignment_path, auth=headers(admin))) == 1
                await call("PATCH", assignment_path, auth=headers(admin), json={"site_ids": [str(a.id), str(b.id)]})
                assert len((await call("GET", "/sites"))["sites"]) == 2
                assert len((await call("GET", "/employees"))["employees"]) == 3
                assert len((await call("GET", "/daily-logs"))["data"]) == 2
                assert len((await call("GET", "/events"))["events"]) == 2
                # Existing full-access and zone-scoped roles retain their scope and writes.
                for user in [admin, hr]:
                    assert len((await call("GET", "/sites", auth=headers(user)))["sites"]) == 2
                    assert len((await call("GET", "/employees/inactive", auth=headers(user)))["employees"]) == 2
                    await call("PUT", f"/employees/{staff[0].id}", auth=headers(user), json={"notes": "Still editable"})
                    await call("GET", "/payroll", auth=headers(user))
                    await call("GET", "/invoices", auth=headers(user))
                assert len((await call("GET", "/sites", auth=headers(zm)))["sites"]) == 1
                await call("POST", "/daily-logs", 201, auth=headers(zm), json=log_body)
                await call("POST", "/daily-logs", 403, auth=headers(zm), json={**log_body, "site_id": str(b.id)})
                # A former employee must disappear even from historical attendance snapshots.
                staff[0].employment_status = EmploymentStatus.RESIGNED
                await db.commit()
                assert (await call("GET", f"/daily-logs/{log['id']}"))["attendance"] == []
                await call("PATCH", assignment_path, auth=headers(admin), json={"site_ids": []})
                assert (await call("GET", "/sites"))["total"] == 0
                assert (await call("GET", "/events"))["total"] == 0
        finally:
            app.dependency_overrides.pop(get_db, None)
            await db.close()
            await transaction.rollback()
    await engine.dispose()
