"""Bulk SMS HTTP flow against the disposable local PostgreSQL only.

Every fixture and request runs inside one connection-level transaction that is rolled back at the end.
The Beem client is always replaced by a client on httpx.MockTransport (or dry-run): no network calls.
"""
import asyncio
import json
import os
from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

import pytest

LOCAL_DB = "localhost" in os.getenv("DATABASE_URL", "") or "127.0.0.1" in os.getenv("DATABASE_URL", "")


@pytest.mark.skipif(not LOCAL_DB, reason="requires local test database")
def test_sms_http_flow():
    asyncio.run(_flow())


class FakeBeem:
    """Records every provider request; fails any batch whose text contains 'Bob' with a 400."""

    def __init__(self):
        import httpx
        self.requests = []

        def handler(request):
            body = json.loads(request.content)
            self.requests.append(body)
            if "Bob" in body["message"]:
                return httpx.Response(400, json={"code": 101, "message": "Invalid phone number"})
            return httpx.Response(200, json={
                "successful": True, "request_id": f"req-{len(self.requests)}", "code": 100, "message": "ok",
                "valid": len(body["recipients"]), "invalid": 0, "duplicates": 0, "opted_out": 0,
                "total_validated": len(body["recipients"]),
            })

        self.transport = httpx.MockTransport(handler)

    def client(self):
        from services.beem import BeemClient

        async def no_sleep(_s):
            return None
        return BeemClient("test-key", "test-secret", "OPSYS", dry_run=False, transport=self.transport, sleep=no_sleep)


async def _flow():
    import httpx
    from sqlalchemy import select, func, update
    from sqlalchemy.ext.asyncio import AsyncSession
    from db.session import engine
    from db.dependencies import get_db
    from server import app
    from models.auth import User
    from models.organization import Organization
    from models.client import Client
    from models.site import Site
    from models.employee import Employee
    from models.enums import UserRole, EmploymentStatus
    from models.zone import Zone, Region
    from models.user_zone_assignment import UserZoneAssignment
    from models.sms import SmsCampaign, SmsMessage
    from services.beem import BeemClient, get_beem_client
    from utils.auth import create_access_token

    fake = FakeBeem()
    state = {"client": fake.client()}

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
        app.dependency_overrides[get_beem_client] = lambda: state["client"]
        saved_env = {k: os.environ.get(k) for k in ("SMS_MAX_RECIPIENTS", "SMS_DISPATCH_TOKEN", "SMS_SETTINGS_KEY")}
        os.environ["SMS_SETTINGS_KEY"] = "offline-settings-test-key"
        os.environ.pop("SMS_MAX_RECIPIENTS", None)
        try:
            org_id, foreign_org = uuid4(), uuid4()
            db.add_all([Organization(id=org_id, org_id=org_id, name="SMS test", slug=f"sms-{org_id}"),
                        Organization(id=foreign_org, org_id=foreign_org, name="SMS foreign", slug=f"sms-{foreign_org}")])

            def user(role, org=org_id):
                return User(org_id=org, email=f"{role.value}-{uuid4()}@example.com", password_hash="unused",
                            first_name="Test", last_name=role.value, role=role)
            admin, hr, zm, sm, guard_user = (user(UserRole.ADMIN), user(UserRole.HR), user(UserRole.ZONE_MANAGER),
                                             user(UserRole.SITE_MANAGER), user(UserRole.GUARD))
            foreign_admin = user(UserRole.ADMIN, foreign_org)
            db.add_all([admin, hr, zm, sm, guard_user, foreign_admin])
            zone_a, zone_b = Zone(org_id=org_id, zone_name="Zone A"), Zone(org_id=org_id, zone_name="Zone B")
            db.add_all([zone_a, zone_b])
            await db.flush()
            region_a = Region(org_id=org_id, zone_id=zone_a.id, region_name="Region A")
            region_b = Region(org_id=org_id, zone_id=zone_b.id, region_name="Region B")
            db.add_all([region_a, region_b])
            db.add(UserZoneAssignment(org_id=org_id, user_id=zm.id, zone_id=zone_a.id, assigned_date=date.today(), status="active"))
            client = Client(org_id=org_id, client_id="SMSC1", client_name="Acme Bank", contact_person="Grace Mushi", phone_1="0754000001")
            foreign_client = Client(org_id=foreign_org, client_id="SMSF", client_name="Foreign", phone_1="0754000009")
            db.add_all([client, foreign_client])
            await db.flush()
            site_a = Site(org_id=org_id, client_id=client.id, site_id="SMSA", site_name="Bank HQ", region_id=region_a.id)
            db.add(site_a)
            await db.flush()

            def emp(first, region, phone, status=EmploymentStatus.ACTIVE, org=org_id, site=None):
                e = Employee(org_id=org, employee_id=f"SMS{uuid4().hex[:6]}", guard_no=f"G{first[:3].upper()}",
                             first_name=first, last_name="Test", physical_address="x", phone_1=phone,
                             employment_status=status, region_id=region.id if region else None,
                             current_site_id=site.id if site else None)
                db.add(e)
                return e
            alice = emp("Alice", region_a, "0712000001", site=site_a)
            bob = emp("Bob", region_a, "+255712000002")
            carol = emp("Carol", region_b, "712000003")
            dan = emp("Dan", region_a, None)
            eve = emp("Eve", region_a, "12345")
            frank = emp("Frank", region_a, "0712000006", status=EmploymentStatus.RESIGNED)
            alice_twin = emp("Alicia", region_a, "0712 000 001")
            foreign_emp = emp("Zed", None, "0712000099", org=foreign_org)
            await db.flush()
            await db.commit()

            def headers(u, org=org_id):
                return {"Authorization": "Bearer " + create_access_token(
                    {"sub": str(u.id), "org_id": str(org), "role": u.role.value})}

            async def sms_rows():
                campaigns = (await db.execute(select(func.count()).select_from(SmsCampaign).where(SmsCampaign.org_id == org_id))).scalar_one()
                messages = (await db.execute(select(func.count()).select_from(SmsMessage).where(SmsMessage.org_id == org_id))).scalar_one()
                return campaigns, messages

            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
                async def call(method, path, expected, user_=admin, org=org_id, **kwargs):
                    response = await http.request(method, "/api" + path, headers=headers(user_, org), **kwargs)
                    assert response.status_code == expected, (method, path, response.status_code, response.text)
                    return response.json()

                ids = lambda *es: [str(e.id) for e in es]  # noqa: E731

                # ---- preview: counts, rendering, writes nothing
                preview = await call("POST", "/sms/preview", 200, json={
                    "message": "Hi {first_name} {guard_no} at {site_name} / {zone_name}",
                    "recipients": {
                        "employee_ids": ids(alice, bob, carol, dan, eve, frank, alice_twin, foreign_emp),
                        "client_ids": ids(client, foreign_client),
                        "manual_numbers": ["0712000003", "bad", "0765111222"],
                    }})
                assert preview["valid_count"] == 5, preview          # alice, bob, carol, client, 0765111222
                assert preview["duplicate_count"] == 2               # alicia (alice's phone) + manual carol
                assert preview["invalid_count"] == 2                 # eve + "bad"
                assert preview["no_phone_count"] == 1                # dan
                assert preview["not_found_count"] == 3               # frank (resigned), foreign employee, foreign client
                assert preview["out_of_zone_count"] == 0
                assert preview["distinct_texts"] == 5
                texts = {s["text"] for s in preview["samples"]}
                assert "Hi Alice GALI at Bank HQ / Zone A" in texts, texts
                assert preview["dry_run"] is False
                reasons = sorted((i["reason"], i["name"] or i["phone"] or i["recipient_type"]) for i in preview["issues"])
                assert reasons == sorted([
                    ("duplicate", "Alicia Test"), ("duplicate", "255712000003"),
                    ("invalid", "Eve Test"), ("invalid", "bad"),
                    ("no_phone", "Dan Test"),
                    ("not_found", "employee"), ("not_found", "employee"), ("not_found", "client"),
                ]), reasons
                dup = next(i for i in preview["issues"] if i["name"] == "Alicia Test")
                assert dup["duplicate_of"] == "Alice Test" and dup["phone"] == "255712000001"
                assert next(i for i in preview["issues"] if i["name"] == "Eve Test")["phone"] == "12345"
                assert preview["issues_truncated"] is False
                assert await sms_rows() == (0, 0)
                settings = await call("GET", "/sms/settings", 200, user_=zm)
                assert settings == {"dry_run": False, "configured": True, "max_recipients": 1000,
                                    "confirm_above": 50, "max_segments": 5, "enabled": True,
                                    "sender_id": "OPSYS", "api_key_set": True, "secret_key_set": True}
                await call("GET", "/sms/settings", 403, user_=sm)

                # ---- filter-based selection
                by_zone = await call("POST", "/sms/preview", 200, json={
                    "message": "x", "recipients": {"employee_filter": {"zone_id": str(zone_a.id)}}})
                # zone A, active only: alice, bob valid; alicia duplicate; dan no phone; eve invalid; frank resigned
                assert (by_zone["valid_count"], by_zone["duplicate_count"]) == (2, 1)
                assert (by_zone["no_phone_count"], by_zone["invalid_count"]) == (1, 1)
                by_site = await call("POST", "/sms/preview", 200, json={
                    "message": "x", "recipients": {"employee_filter": {"site_id": str(site_a.id)}}})
                assert by_site["valid_count"] == 1

                # ---- zone manager: in/out of zone, no clients/manual
                zm_preview = await call("POST", "/sms/preview", 200, user_=zm, json={
                    "message": "Hi {first_name}", "recipients": {"employee_ids": ids(alice, carol)}})
                assert (zm_preview["valid_count"], zm_preview["out_of_zone_count"]) == (1, 1)
                assert zm_preview["issues"] == []  # out-of-zone employees are counted, never named
                zm_filter = await call("POST", "/sms/preview", 200, user_=zm, json={
                    "message": "x", "recipients": {"employee_filter": {"zone_id": str(zone_b.id)}}})
                assert (zm_filter["valid_count"], zm_filter["out_of_zone_count"]) == (0, 1)
                await call("POST", "/sms/preview", 403, user_=zm, json={"message": "x", "recipients": {"client_ids": ids(client)}})
                await call("POST", "/sms/preview", 403, user_=zm, json={"message": "x", "recipients": {"manual_numbers": ["0712000001"]}})
                zm_campaign = await call("POST", "/sms/campaigns", 201, user_=zm, json={
                    "message": "Hi {first_name}", "recipients": {"employee_ids": ids(alice, carol)}})
                assert zm_campaign["recipient_count"] == 1 and zm_campaign["status"] == "sent"
                assert fake.requests[-1]["recipients"] == [{"recipient_id": 1, "dest_addr": "255712000001"}]

                # ---- site manager and other roles are denied
                for path, method in [("/sms/preview", "POST"), ("/sms/campaigns", "GET"), ("/sms/balance", "GET")]:
                    kwargs = {"json": {"message": "x", "recipients": {}}} if method == "POST" else {}
                    await call(method, path, 403, user_=sm, **kwargs)
                    await call(method, path, 403, user_=guard_user, **kwargs)
                await call("GET", "/sms/balance", 403, user_=zm)

                # ---- identical rendered texts share one provider request
                before = len(fake.requests)
                same = await call("POST", "/sms/campaigns", 201, json={
                    "name": "Same", "message": "Shift change tonight", "recipients": {"employee_ids": ids(alice, bob, carol)}})
                assert len(fake.requests) == before + 1
                assert len(fake.requests[-1]["recipients"]) == 3
                assert same["status"] == "sent" and same["status_counts"]["sent"] == 3

                # ---- partial failure: Bob's batch gets a 400 (not retried), Alice's succeeds
                before = len(fake.requests)
                partial = await call("POST", "/sms/campaigns", 201, json={
                    "message": "Hi {first_name}", "recipients": {"employee_ids": ids(alice, bob)}})
                assert len(fake.requests) == before + 2  # one per distinct text, the 400 was not retried
                assert partial["status"] == "partial"
                detail = await call("GET", f"/sms/campaigns/{partial['id']}", 200)
                by_name = {m["name"]: m for m in detail["messages"]}
                assert by_name["Alice Test"]["status"] == "sent" and by_name["Alice Test"]["provider_message_id"].startswith("req-")
                assert by_name["Alice Test"]["rendered_text"] == "Hi Alice"
                assert by_name["Bob Test"]["status"] == "failed" and "101" in by_name["Bob Test"]["error"]
                assert by_name["Bob Test"]["provider_message_id"] is None

                # ---- dry-run sends nothing
                import httpx as _httpx

                def explode(_request):
                    raise AssertionError("network call in dry-run")
                state["client"] = BeemClient(None, None, None, dry_run=True, transport=_httpx.MockTransport(explode))
                dry = await call("POST", "/sms/campaigns", 201, json={
                    "message": "Hi {first_name}", "recipients": {"employee_ids": ids(alice, bob)}})
                assert dry["status"] == "sent" and dry["dry_run"] is True
                assert state["client"].network_calls == 0
                dry_detail = await call("GET", f"/sms/campaigns/{dry['id']}", 200)
                assert all(m["provider_message_id"].startswith("dryrun-") for m in dry_detail["messages"])
                balance = await call("GET", "/sms/balance", 200, user_=hr)
                assert balance == {"credit_balance": None, "dry_run": True}

                # ---- live mode without credentials refuses before writing
                state["client"] = BeemClient(None, None, None, dry_run=False)
                campaigns_before = await sms_rows()
                await call("POST", "/sms/campaigns", 503, json={"message": "x", "recipients": {"employee_ids": ids(alice)}})
                assert await sms_rows() == campaigns_before
                state["client"] = fake.client()

                # ---- limits
                many = [f"07650{i:05d}" for i in range(51)]
                await call("POST", "/sms/campaigns", 400, json={"message": "x", "recipients": {"manual_numbers": many}})
                state["client"] = BeemClient(None, None, None, dry_run=True)
                ok_many = await call("POST", "/sms/campaigns", 201, json={"message": "x", "confirm": True, "recipients": {"manual_numbers": many}})
                assert ok_many["recipient_count"] == 51
                os.environ["SMS_MAX_RECIPIENTS"] = "2"
                await call("POST", "/sms/campaigns", 400, json={"message": "x", "recipients": {"employee_ids": ids(alice, bob, carol)}})
                os.environ.pop("SMS_MAX_RECIPIENTS")
                await call("POST", "/sms/campaigns", 400, json={"message": "a" * 800, "recipients": {"employee_ids": ids(alice)}})
                await call("POST", "/sms/campaigns", 422, json={"message": "   ", "recipients": {"employee_ids": ids(alice)}})
                await call("POST", "/sms/campaigns", 400, json={"message": "x", "recipients": {"employee_ids": ids(dan)}})
                state["client"] = fake.client()

                # ---- schedule, cancel, process, dispatch
                future = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
                before = len(fake.requests)
                scheduled = await call("POST", "/sms/campaigns", 201, json={
                    "message": "Later", "scheduled_at": future, "recipients": {"employee_ids": ids(alice)}})
                assert scheduled["status"] == "queued" and len(fake.requests) == before
                await call("POST", f"/sms/campaigns/{scheduled['id']}/process", 409)
                cancelled = await call("POST", f"/sms/campaigns/{scheduled['id']}/cancel", 200)
                assert cancelled["status"] == "cancelled"
                await call("POST", f"/sms/campaigns/{scheduled['id']}/cancel", 409)
                await call("POST", f"/sms/campaigns/{same['id']}/cancel", 409)  # already sent
                await call("POST", "/sms/campaigns", 400, json={
                    "message": "x", "scheduled_at": (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat(),
                    "recipients": {"employee_ids": ids(alice)}})

                due = await call("POST", "/sms/campaigns", 201, json={
                    "message": "Due soon", "scheduled_at": future, "recipients": {"employee_ids": ids(alice, carol)}})
                await db.execute(update(SmsCampaign).where(SmsCampaign.id == due["id"])
                                 .values(scheduled_at=datetime.now(timezone.utc) - timedelta(minutes=1)))
                await db.commit()
                os.environ.pop("SMS_DISPATCH_TOKEN", None)
                r = await http.post("/api/sms/dispatch", headers={"X-Dispatch-Token": "anything"})
                assert r.status_code == 503
                os.environ["SMS_DISPATCH_TOKEN"] = "test-dispatch-token"
                r = await http.post("/api/sms/dispatch", headers={"X-Dispatch-Token": "wrong"})
                assert r.status_code == 401
                r = await http.post("/api/sms/dispatch", headers={"X-Dispatch-Token": "test-dispatch-token"})
                assert r.status_code == 200, r.text
                assert {"id": due["id"], "status": "sent"} in r.json()["processed"]
                cancelled_detail = await call("GET", f"/sms/campaigns/{scheduled['id']}", 200)
                assert cancelled_detail["campaign"]["status"] == "cancelled"
                assert cancelled_detail["campaign"]["status_counts"]["sent"] == 0

                # ---- listing, zone-manager visibility, foreign org isolation
                listing = await call("GET", "/sms/campaigns?page_size=100", 200)
                assert listing["total"] >= 7 and {"campaigns", "total", "page", "page_size", "total_pages"} <= set(listing)
                only_cancelled = await call("GET", "/sms/campaigns?status=cancelled", 200)
                assert [c["id"] for c in only_cancelled["campaigns"]] == [scheduled["id"]]
                zm_list = await call("GET", "/sms/campaigns", 200, user_=zm)
                assert [c["id"] for c in zm_list["campaigns"]] == [zm_campaign["id"]]
                await call("GET", f"/sms/campaigns/{same['id']}", 404, user_=zm)
                await call("POST", f"/sms/campaigns/{same['id']}/cancel", 404, user_=zm)
                foreign_list = await call("GET", "/sms/campaigns", 200, user_=foreign_admin, org=foreign_org)
                assert foreign_list["total"] == 0
                await call("GET", f"/sms/campaigns/{same['id']}", 404, user_=foreign_admin, org=foreign_org)
                await call("POST", f"/sms/campaigns/{scheduled['id']}/cancel", 404, user_=foreign_admin, org=foreign_org)
                foreign_preview = await call("POST", "/sms/preview", 200, user_=foreign_admin, org=foreign_org, json={
                    "message": "x", "recipients": {"employee_ids": ids(alice), "client_ids": ids(client)}})
                assert (foreign_preview["valid_count"], foreign_preview["not_found_count"]) == (0, 2)

                # ---- saved settings, permission checks, tenant isolation and paused dispatch
                pause = {"enabled": False, "dry_run": False, "sender_id": "TENANT",
                         "api_key": "tenant-api", "secret_key": "tenant-secret"}
                await call("PUT", "/sms/settings", 403, user_=hr, json=pause)
                await call("PUT", "/sms/settings", 403, user_=zm, json=pause)
                paused = await call("PUT", "/sms/settings", 200, json=pause)
                assert not paused["enabled"] and "tenant-api" not in str(paused)
                read = await call("GET", "/sms/settings", 200)
                assert read["sender_id"] == "TENANT" and read["api_key_set"]
                foreign_settings = await call("GET", "/sms/settings", 200, user_=foreign_admin, org=foreign_org)
                assert foreign_settings["sender_id"] == "OPSYS" and foreign_settings["enabled"]
                await call("POST", "/sms/campaigns", 409, json={"message": "paused", "recipients": {"employee_ids": ids(alice)}})
                before = len(fake.requests)
                await http.post("/api/sms/dispatch", headers={"X-Dispatch-Token": "test-dispatch-token"})
                assert len(fake.requests) == before
                enabled = await call("PUT", "/sms/settings", 200, json={"enabled": True, "dry_run": False, "sender_id": "TENANT"})
                assert enabled["api_key_set"] and enabled["secret_key_set"]
                sent = await call("POST", "/sms/campaigns", 201, json={"message": "settings saved", "recipients": {"employee_ids": ids(alice)}})
                assert sent["status"] == "sent"

        finally:
            for key, value in saved_env.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
            app.dependency_overrides.pop(get_db, None)
            app.dependency_overrides.pop(get_beem_client, None)
            await db.close()
            await transaction.rollback()
