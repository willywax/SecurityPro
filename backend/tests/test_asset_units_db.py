"""Individual asset tracking, Phase 1: HTTP + database behaviour against the disposable Docker Postgres.

Needs DATABASE_URL on localhost (skipped otherwise). Unlike the rollback-only site-manager test, parallel
registrations need real concurrent transactions, so this test commits rows for a throwaway organisation
(random ids) and deletes everything it created in `finally`. Single test on purpose: db.session owns one
module-level engine bound to one event loop.
"""
import asyncio
import os
from datetime import date
from uuid import uuid4

import pytest

DB_URL = os.getenv("DATABASE_URL", "")


@pytest.mark.skipif("localhost" not in DB_URL and "127.0.0.1" not in DB_URL, reason="requires local test database")
def test_asset_units_phase1():
    asyncio.run(_flow())


async def _flow():
    import httpx
    from sqlalchemy import select, func, text, update
    from sqlalchemy.exc import IntegrityError
    from db.session import AsyncSessionLocal, engine
    from server import app
    from models.auth import User
    from models.employee import Employee
    from models.enums import UserRole, EmploymentStatus
    from models.inventory import AssetUnit
    from models.organization import Organization
    from models.user_zone_assignment import UserZoneAssignment
    from models.zone import Zone, Region
    from utils.auth import create_access_token

    org_id, foreign_org = uuid4(), uuid4()
    tag = org_id.hex[:8]

    try:
        # ── fixtures (committed) ──────────────────────────────────────────────
        async with AsyncSessionLocal() as db:
            db.add(Organization(id=org_id, org_id=org_id, name="Units test", slug=f"units-{org_id}"))
            users = {}
            for key, role in [("admin", UserRole.ADMIN), ("hr", UserRole.HR), ("zm_a", UserRole.ZONE_MANAGER),
                              ("zm_b", UserRole.ZONE_MANAGER), ("zm_none", UserRole.ZONE_MANAGER)]:
                users[key] = User(org_id=org_id, email=f"{key}-{org_id}@example.com", password_hash="unused",
                                  first_name=key, last_name="Test", role=role)
                db.add(users[key])
            zone_a, zone_b = Zone(org_id=org_id, zone_name="Zone A"), Zone(org_id=org_id, zone_name="Zone B")
            db.add_all([zone_a, zone_b])
            await db.flush()
            reg_a = Region(org_id=org_id, zone_id=zone_a.id, region_name="Region A")
            reg_b = Region(org_id=org_id, zone_id=zone_b.id, region_name="Region B")
            reg_c = Region(org_id=org_id, zone_id=zone_a.id, region_name="Region C (no code)")
            reg_d = Region(org_id=org_id, zone_id=zone_a.id, region_name="Region D")
            db.add_all([reg_a, reg_b, reg_c, reg_d])
            db.add(UserZoneAssignment(org_id=org_id, user_id=users["zm_a"].id, zone_id=zone_a.id,
                                      assigned_date=date.today(), status="active"))
            db.add(UserZoneAssignment(org_id=org_id, user_id=users["zm_b"].id, zone_id=zone_b.id,
                                      assigned_date=date.today(), status="active"))
            emp = Employee(org_id=org_id, employee_id=f"T{tag}", first_name="Guard", last_name="Test",
                           physical_address="Test address", phone_1="0712345678",
                           employment_status=EmploymentStatus.ACTIVE)
            db.add(emp)
            await db.commit()
            ids = {k: u.id for k, u in users.items()}
            region_ids = {"a": reg_a.id, "b": reg_b.id, "c": reg_c.id, "d": reg_d.id}
            emp_id = emp.id

        def auth(key=None, role=None, org=None, user_id=None):
            claims = {"sub": str(user_id or ids[key]), "org_id": str(org or org_id), "role": role or key}
            return {"Authorization": "Bearer " + create_access_token(claims)}

        admin = auth("admin")
        hr = auth("hr")
        zm_a, zm_b, zm_none = auth("zm_a", "zone_manager"), auth("zm_b", "zone_manager"), auth("zm_none", "zone_manager")
        site_manager = auth(role="site_manager", user_id=uuid4())
        foreign_admin = auth(role="admin", org=foreign_org, user_id=uuid4())

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", timeout=60) as client:
            async def call(method, path, expected, who=admin, **kw):
                r = await client.request(method, "/api" + path, headers=who, **kw)
                assert r.status_code == expected, (method, path, "expected", expected, "got", r.status_code, r.text)
                return r.json() if r.content else None

            # ── region codes ──────────────────────────────────────────────────
            await call("PUT", f"/regions/{region_ids['a']}", 403, zm_a, json={"region_code": "DSM"})
            await call("PUT", f"/regions/{region_ids['a']}", 400, admin, json={"region_code": "D1"})
            r = await call("PUT", f"/regions/{region_ids['a']}", 200, admin, json={"region_code": "dsm"})
            assert r["region_code"] == "DSM"
            await call("PUT", f"/regions/{region_ids['b']}", 200, hr, json={"region_code": "ARU"})
            await call("PUT", f"/regions/{region_ids['d']}", 409, admin, json={"region_code": "DSM"})  # unique per org
            await call("PUT", f"/regions/{region_ids['d']}", 200, admin, json={"region_code": "MWZ"})
            # region C deliberately keeps no code

            # ── stores ────────────────────────────────────────────────────────
            await call("POST", "/stores", 403, zm_a, json={"store_name": "ZM store"})
            await call("POST", "/stores", 403, site_manager, json={"store_name": "SM store"})
            central = await call("POST", "/stores", 201, admin, json={"store_name": "Central"})
            assert central["region_id"] is None
            await call("POST", "/stores", 409, admin, json={"store_name": "Second central"})
            store_a = await call("POST", "/stores", 201, hr, json={"store_name": "Store A", "region_id": str(region_ids["a"])})
            store_b = await call("POST", "/stores", 201, admin, json={"store_name": "Store B", "region_id": str(region_ids["b"])})
            store_c = await call("POST", "/stores", 201, admin, json={"store_name": "Store C", "region_id": str(region_ids["c"])})
            assert store_a["region_code"] == "DSM" and store_a["zone_id"] == str(zone_a.id)
            await call("POST", "/stores", 409, admin, json={"store_name": "Dup A", "region_id": str(region_ids["a"])})
            await call("POST", "/stores", 404, admin, json={"store_name": "Bad", "region_id": str(uuid4())})
            await call("POST", "/stores", 404, admin, json={"store_name": "Bad", "region_id": str(region_ids["d"]),
                                                            "manager_id": str(uuid4())})

            assert len(await call("GET", "/stores", 200, admin)) == 4
            assert {s["id"] for s in await call("GET", "/stores", 200, zm_a)} == {store_a["id"], store_c["id"]}
            assert {s["id"] for s in await call("GET", "/stores", 200, zm_b)} == {store_b["id"]}
            assert await call("GET", "/stores", 200, zm_none) == []
            await call("GET", "/stores", 403, site_manager)
            assert await call("GET", "/stores", 200, foreign_admin) == []
            await call("GET", f"/stores/{store_a['id']}", 200, zm_a)
            await call("GET", f"/stores/{store_a['id']}", 403, zm_b)
            await call("GET", f"/stores/{central['id']}", 403, zm_a)   # regionless store is out of every zone
            await call("GET", f"/stores/{central['id']}", 200, hr)
            await call("GET", f"/stores/{store_a['id']}", 404, foreign_admin)
            await call("PATCH", f"/stores/{store_a['id']}", 403, zm_a, json={"phone": "1"})
            r = await call("PATCH", f"/stores/{store_a['id']}", 200, admin, json={"phone": "0700000000"})
            assert r["phone"] == "0700000000"
            await call("PATCH", f"/stores/{store_a['id']}", 400, admin, json={"status": "bogus"})

            # ── items: short code, tracking mode ──────────────────────────────
            types = await call("POST", "/asset-types", 201, admin, json={"type_name": f"Type {tag}"})
            base = {"asset_type_id": types["id"], "store_id": central["id"]}
            await call("POST", "/inventory", 400, admin, json={**base, "item_name": "Rifle", "tracking_mode": "individual"})
            await call("POST", "/inventory", 400, admin, json={**base, "item_name": "Rifle", "tracking_mode": "individual",
                                                            "short_code": "RIF", "initial_count": 3})
            await call("POST", "/inventory", 403, zm_a, json={**base, "item_name": "Rifle", "tracking_mode": "individual", "short_code": "RIF"})
            rifle = await call("POST", "/inventory", 201, admin, json={**base, "item_name": "Rifle", "tracking_mode": "individual", "short_code": "rif"})
            assert rifle["short_code"] == "RIF" and rifle["tracking_mode"] == "individual"
            await call("POST", "/inventory", 409, hr, json={**base, "item_name": "Other rifle", "short_code": "RIF"})
            torch = await call("POST", "/inventory", 201, admin, json={**base, "item_name": "Torch", "initial_count": 5})
            assert torch["tracking_mode"] == "bulk" and torch["short_code"] is None

            # switching to individual needs zero stock, no issuance history and a short code
            await call("PATCH", f"/inventory/{torch['id']}", 409, admin, json={"tracking_mode": "individual", "short_code": "TRC"})
            radio = await call("POST", "/inventory", 201, admin, json={**base, "item_name": "Radio", "initial_count": 2})
            iss = await call("POST", "/issuances", 201, admin, json={
                "item_id": radio["id"], "issued_to_type": "employee", "issued_to_id": str(emp_id), "quantity": 1,
                "issue_date": str(date.today()), "issue_condition": "good"})
            await call("POST", f"/issuances/{iss['id']}/return", 200, admin, json={"quantity_returned": 1, "return_condition": "good"})
            await call("POST", f"/inventory/{radio['id']}/adjust", 200, admin, json={"quantity": 2, "direction": "out", "reason": "clear"})
            await call("PATCH", f"/inventory/{radio['id']}", 409, admin, json={"tracking_mode": "individual", "short_code": "RAD"})
            cap = await call("POST", "/inventory", 201, admin, json={**base, "item_name": "Cap"})
            await call("PATCH", f"/inventory/{cap['id']}", 409, admin, json={"tracking_mode": "individual"})  # no short code
            await call("PATCH", f"/inventory/{cap['id']}", 403, zm_a, json={"tracking_mode": "individual", "short_code": "CAP"})
            r = await call("PATCH", f"/inventory/{cap['id']}", 200, hr, json={"tracking_mode": "individual", "short_code": "CAP"})
            assert r["tracking_mode"] == "individual"
            r = await call("PATCH", f"/inventory/{cap['id']}", 200, admin, json={"tracking_mode": "bulk"})
            assert r["tracking_mode"] == "bulk"

            # ── count-based flows: bulk unchanged, individual -> 409 ──────────
            def counts(item):
                return (item["current_count"], item["issued_count"], item["written_off_count"])
            t = await call("POST", f"/inventory/{torch['id']}/receive", 200, admin, json={"quantity": 3, "transaction_date": str(date.today())})
            assert counts(t) == (8, 0, 0)
            tiss = await call("POST", "/issuances", 201, admin, json={
                "item_id": torch["id"], "issued_to_type": "employee", "issued_to_id": str(emp_id), "quantity": 2,
                "issue_date": str(date.today()), "issue_condition": "good"})
            assert counts(await call("GET", f"/inventory/{torch['id']}", 200, admin)) == (8, 2, 0)
            await call("POST", f"/issuances/{tiss['id']}/return", 200, admin, json={"quantity_returned": 2, "return_condition": "good"})
            t = await call("POST", f"/inventory/{torch['id']}/write-off", 200, admin, json={
                "quantity": 1, "reason": "damaged", "reason_details": "dropped", "write_off_date": str(date.today())})
            assert counts(t) == (7, 0, 1)
            t = await call("POST", f"/inventory/{torch['id']}/adjust", 200, admin, json={"quantity": 1, "direction": "out", "reason": "recount"})
            assert counts(t) == (6, 0, 1)
            await call("POST", f"/employees/{emp_id}/assets/issue", 201, admin, json={"item_id": torch["id"], "quantity": 1})

            rid = rifle["id"]
            await call("POST", f"/inventory/{rid}/receive", 409, admin, json={"quantity": 1, "transaction_date": str(date.today())})
            await call("POST", f"/inventory/{rid}/write-off", 409, admin, json={
                "quantity": 1, "reason": "lost", "reason_details": "x", "write_off_date": str(date.today())})
            await call("POST", f"/inventory/{rid}/adjust", 409, admin, json={"quantity": 1, "direction": "in", "reason": "x"})
            await call("POST", "/issuances", 409, admin, json={
                "item_id": rid, "issued_to_type": "employee", "issued_to_id": str(emp_id), "quantity": 1,
                "issue_date": str(date.today()), "issue_condition": "good"})
            await call("POST", f"/employees/{emp_id}/assets/issue", 409, admin, json={"item_id": rid, "quantity": 1})
            overview = await call("GET", f"/employees/{emp_id}/assets/overview", 200, admin)
            offered = {i["item_id"]: i for i in overview["available_inventory"]}
            # Phase 2: individual items are offered too, flagged so the UI picks units instead of a quantity
            assert offered[torch["id"]]["tracking_mode"] == "bulk"
            assert offered[rid]["tracking_mode"] == "individual" and offered[rid]["available_count"] == 0

            # ── registration ──────────────────────────────────────────────────
            def reg(item=rid, store=store_a["id"], qty=1, **extra):
                return {"item_id": item, "store_id": store, "quantity": qty, **extra}
            await call("POST", "/asset-units/register", 403, zm_a, json=reg())
            await call("POST", "/asset-units/register", 403, site_manager, json=reg())
            await call("POST", "/asset-units/register", 422, admin, json=reg(qty=0))
            await call("POST", "/asset-units/register", 422, admin, json=reg(qty=501))
            await call("POST", "/asset-units/register", 409, admin, json=reg(item=torch["id"]))      # bulk item
            await call("POST", "/asset-units/register", 404, foreign_admin, json=reg())
            await call("POST", "/asset-units/register", 409, admin, json=reg(store=store_c["id"]))   # region has no code
            await call("POST", "/asset-units/register", 400, admin, json=reg(store=central["id"]))   # series needed
            await call("POST", "/asset-units/register", 400, admin, json=reg(store=central["id"], series_region_code="ZZZ"))
            await call("POST", "/asset-units/register", 400, admin, json=reg(series_region_code="ARU"))  # != store region
            await call("POST", "/asset-units/register", 400, admin, json=reg(qty=2, manufacturer_serials=["only-one"]))
            await call("POST", "/asset-units/register", 400, admin, json=reg(condition="shiny"))

            r = await call("POST", "/asset-units/register", 201, hr, json=reg(qty=3, size="L", unit_cost=1500000, manufacturer_serials=["M1", "M2", "M3"]))
            assert r["codes"] == ["RIF-DSM-0001", "RIF-DSM-0002", "RIF-DSM-0003"]
            assert [u["manufacturer_serial"] for u in r["units"]] == ["M1", "M2", "M3"]
            assert all(u["status"] == "in_store" and u["generation"] == 1 for u in r["units"])
            first_unit = r["units"][0]
            r = await call("POST", "/asset-units/register", 201, admin, json=reg(store=central["id"], series_region_code="dsm", qty=2))
            assert r["codes"] == ["RIF-DSM-0004", "RIF-DSM-0005"]   # same series continues from a regionless store
            central_unit = r["units"][0]
            # Phase 2: an individual item's numbers are derived from unit statuses (the stored count fields stay 0)
            assert counts(await call("GET", f"/inventory/{rid}", 200, admin)) == (5, 0, 0)

            # parallel registrations never collide
            results = await asyncio.gather(*[
                client.post("/api/asset-units/register", headers=admin, json=reg(store=store_b["id"], qty=5)) for _ in range(8)
            ])
            assert [x.status_code for x in results] == [201] * 8, [x.text for x in results if x.status_code != 201]
            codes = [c for x in results for c in x.json()["codes"]]
            assert len(codes) == 40 and len(set(codes)) == 40
            assert set(codes) == {f"RIF-ARU-{n:04d}" for n in range(1, 41)}

            # serial formatting grows to five digits and never wraps (counter forced just below 10000)
            async with AsyncSessionLocal() as db:
                await db.execute(text("UPDATE asset_unit_counters SET last_serial = 9999 WHERE org_id = :o AND region_code = 'ARU'"),
                                 {"o": org_id})
                await db.commit()
            r = await call("POST", "/asset-units/register", 201, admin, json=reg(store=store_b["id"], qty=2))
            assert r["codes"] == ["RIF-ARU-10000", "RIF-ARU-10001"]

            # ── partial unique index (database level) ─────────────────────────
            async def insert(code, status, generation, serial):
                async with AsyncSessionLocal() as db:
                    db.add(AssetUnit(org_id=org_id, item_id=rifle_uuid, store_id=store_a_uuid, series_region_code="TST",
                                     unit_code=code, serial_no=serial, status=status, generation=generation))
                    await db.commit()
            from uuid import UUID
            rifle_uuid, store_a_uuid = UUID(rid), UUID(store_a["id"])
            await insert("RIF-TST-0001", "in_store", 1, 1)
            with pytest.raises(IntegrityError):
                await insert("RIF-TST-0001", "in_store", 2, 1)        # second live unit with the same code
            with pytest.raises(IntegrityError):
                await insert("RIF-TST-0001", "damaged", 3, 1)         # damaged is still live
            async with AsyncSessionLocal() as db:
                await db.execute(update(AssetUnit).where(AssetUnit.org_id == org_id, AssetUnit.unit_code == "RIF-TST-0001")
                                 .values(status="written_off"))
                await db.commit()
            await insert("RIF-TST-0001", "in_store", 2, 1)            # reuse allowed once the old one is written off
            with pytest.raises(IntegrityError):
                await insert("RIF-TST-0001", "in_store", 3, 1)        # but only one live at a time
            with pytest.raises(IntegrityError):
                await insert("RIF-TST-0001", "written_off", 2, 1)     # (code, generation) is unique
            await insert("RIF-TST-0001", "written_off", 3, 1)         # any number of written-off generations
            with pytest.raises(IntegrityError):
                await insert("RIF-TST-0002", "retired", 1, 2)         # status check constraint

            # ── write-off ─────────────────────────────────────────────────────
            uid = first_unit["id"]
            reason = "Barrel cracked beyond repair"
            await call("POST", f"/asset-units/{uid}/write-off", 403, zm_a, json={"reason": reason})
            await call("POST", f"/asset-units/{uid}/write-off", 400, admin, json={"reason": "too short"})
            await call("POST", f"/asset-units/{uid}/write-off", 404, foreign_admin, json={"reason": reason})
            async with AsyncSessionLocal() as db:   # an issued unit cannot be written off in Phase 1
                await db.execute(update(AssetUnit).where(AssetUnit.id == UUID(central_unit["id"]))
                                 .values(status="issued", holder_type="employee", holder_id=emp_id))
                await db.commit()
            await call("POST", f"/asset-units/{central_unit['id']}/write-off", 409, admin, json={"reason": reason})
            # replacement refused while the unit is live
            await call("POST", f"/asset-units/{uid}/replace", 409, admin, json={})

            r = await call("POST", f"/asset-units/{uid}/write-off", 200, hr, json={"reason": reason})
            assert r["status"] == "written_off" and r["holder_id"] is None
            assert [e["event_type"] for e in r["events"]] == ["registered", "written_off"]
            assert r["events"][-1]["from_status"] == "in_store" and r["events"][-1]["notes"] == reason
            await call("POST", f"/asset-units/{uid}/write-off", 409, admin, json={"reason": reason})   # already written off
            it = await call("GET", f"/inventory/{rid}", 200, admin)      # derived: registered == sum of the status counts
            assert it["registered_count"] == sum(it["unit_counts"].values()) and it["issued_count"] == 1

            async with AsyncSessionLocal() as db:    # damaged units can be written off
                await db.execute(update(AssetUnit).where(AssetUnit.org_id == org_id, AssetUnit.unit_code == "RIF-DSM-0002")
                                 .values(status="damaged"))
                await db.commit()
            second = (await call("GET", f"/asset-units?search=RIF-DSM-0002", 200, admin))["asset_units"][0]
            await call("POST", f"/asset-units/{second['id']}/write-off", 200, admin, json={"reason": reason})

            # ── replacement ───────────────────────────────────────────────────
            async with AsyncSessionLocal() as db:
                counter_before = (await db.execute(text(
                    "SELECT last_serial FROM asset_unit_counters WHERE org_id=:o AND region_code='DSM'"), {"o": org_id})).scalar_one()
            await call("POST", f"/asset-units/{uid}/replace", 403, zm_a, json={})
            await call("POST", f"/asset-units/{uid}/replace", 404, foreign_admin, json={})
            await call("POST", f"/asset-units/{uid}/replace", 400, admin, json={"condition": "shiny"})
            new = await call("POST", f"/asset-units/{uid}/replace", 201, hr, json={"condition": "good", "manufacturer_serial": "N1", "notes": "Issued by supplier"})
            assert new["unit_code"] == "RIF-DSM-0001" and new["generation"] == 2 and new["replaces_unit_id"] == uid
            assert new["status"] == "in_store" and new["id"] != uid and new["size"] == "L"
            assert [e["event_type"] for e in new["events"]] == ["replacement_registered"]
            async with AsyncSessionLocal() as db:
                counter_after = (await db.execute(text(
                    "SELECT last_serial FROM asset_unit_counters WHERE org_id=:o AND region_code='DSM'"), {"o": org_id})).scalar_one()
                live = (await db.execute(select(func.count()).select_from(AssetUnit).where(
                    AssetUnit.org_id == org_id, AssetUnit.unit_code == "RIF-DSM-0001", AssetUnit.status != "written_off"))).scalar_one()
            assert counter_after == counter_before          # replacements never consume a serial
            assert live == 1                                # exactly one live unit per code
            old = await call("GET", f"/asset-units/{uid}", 200, admin)
            assert old["status"] == "written_off" and [e["event_type"] for e in old["events"]] == ["registered", "written_off", "replaced"]
            await call("POST", f"/asset-units/{uid}/replace", 409, admin, json={})        # cannot be replaced twice
            await call("POST", f"/asset-units/{new['id']}/replace", 409, admin, json={})  # live units cannot be replaced
            await call("POST", f"/asset-units/{new['id']}/write-off", 200, admin, json={"reason": "Lost its zero in the field"})
            third = await call("POST", f"/asset-units/{new['id']}/replace", 201, admin, json={})
            assert third["generation"] == 3 and third["unit_code"] == "RIF-DSM-0001" and third["replaces_unit_id"] == new["id"]
            await call("POST", f"/asset-units/{uid}/replace", 409, admin, json={})        # superseded generation

            # next registration continues after the highest serial, not the replaced code
            r = await call("POST", "/asset-units/register", 201, admin, json=reg(qty=1))
            assert r["codes"] == ["RIF-DSM-0006"]

            # ── immutability / guards ─────────────────────────────────────────
            await call("PUT", f"/regions/{region_ids['a']}", 409, admin, json={"region_code": "XYZ"})
            await call("PUT", f"/regions/{region_ids['a']}", 200, admin, json={"region_code": "DSM", "notes": "same code is fine"})
            await call("DELETE", f"/regions/{region_ids['a']}", 400, admin)                      # has a store
            await call("PATCH", f"/stores/{store_a['id']}", 409, admin, json={"region_id": str(region_ids["d"])})  # holds units
            await call("PATCH", f"/inventory/{rid}", 409, admin, json={"short_code": "RFL"})     # units exist
            await call("PATCH", f"/inventory/{rid}", 409, admin, json={"tracking_mode": "bulk"})
            await call("DELETE", f"/inventory/{rid}", 400, admin)
            await call("POST", "/inventory", 409, admin, json={**base, "item_name": "Dup code", "short_code": "RIF"})

            # ── reads: scoping, summary, org isolation ────────────────────────
            everything = await call("GET", "/asset-units?page_size=100", 200, admin)
            total = everything["total"]
            assert total > 50 and everything["page"] == 1
            listing_a = await call("GET", "/asset-units?page_size=100", 200, zm_a)
            assert listing_a["total"] > 0 and {u["store_id"] for u in listing_a["asset_units"]} == {store_a["id"]}
            listing_b = await call("GET", "/asset-units?page_size=100", 200, zm_b)
            assert {u["store_id"] for u in listing_b["asset_units"]} == {store_b["id"]}
            assert (await call("GET", "/asset-units", 200, zm_none))["total"] == 0
            await call("GET", "/asset-units", 403, site_manager)
            assert (await call("GET", "/asset-units", 200, foreign_admin))["total"] == 0
            assert (await call("GET", f"/asset-units?store_id={store_a['id']}&status_filter=written_off", 200, admin))["total"] >= 3

            await call("GET", f"/asset-units/{central_unit['id']}", 403, zm_a)       # central store: out of every zone
            await call("GET", f"/asset-units/{first_unit['id']}", 403, zm_b)
            await call("GET", f"/asset-units/{first_unit['id']}", 200, zm_a)
            await call("GET", f"/asset-units/{first_unit['id']}", 404, foreign_admin)
            await call("GET", f"/asset-units/{first_unit['id']}", 403, site_manager)

            summary = await call("GET", f"/asset-units/summary?item_id={rid}", 200, admin)
            assert summary["total"] == total
            assert sum(summary["totals_by_status"].values()) == total
            assert {row["store_name"] for row in summary["rows"]} == {"Central", "Store A", "Store B"}
            row = next(x for x in summary["rows"] if x["store_name"] == "Store B" and x["status"] == "in_store")
            assert row["count"] == 42 and row["region_code"] == "ARU"
            zs = await call("GET", "/asset-units/summary", 200, zm_a)
            assert {x["store_name"] for x in zs["rows"]} == {"Store A"}
            assert (await call("GET", "/asset-units/summary", 200, zm_none))["total"] == 0
            await call("GET", "/asset-units/summary", 403, site_manager)
            assert (await call("GET", "/asset-units/summary", 200, foreign_admin))["total"] == 0

            # existing read endpoints stay reachable for zone managers (count flow unaffected)
            await call("GET", "/inventory", 200, zm_a)
            await call("GET", "/store", 200, admin)
    finally:
        async with AsyncSessionLocal() as db:
            p = {"o": org_id}
            await db.execute(text("DELETE FROM asset_unit_events WHERE org_id = :o"), p)
            await db.execute(text("UPDATE asset_units SET replaces_unit_id = NULL WHERE org_id = :o"), p)
            await db.execute(text("DELETE FROM asset_units WHERE org_id = :o"), p)
            await db.execute(text("DELETE FROM asset_unit_counters WHERE org_id = :o"), p)
            for table in ("inventory_issuances", "inventory_transactions", "written_off_register"):
                await db.execute(text(f"DELETE FROM {table} WHERE org_id = :o"), p)
            await db.execute(text("DELETE FROM inventory_items WHERE org_id = :o"), p)
            await db.execute(text("DELETE FROM asset_types WHERE org_id = :o"), p)
            await db.execute(text("DELETE FROM stores WHERE org_id = :o"), p)
            await db.execute(text("DELETE FROM employees WHERE org_id = :o"), p)
            await db.execute(text("DELETE FROM user_zone_assignments WHERE org_id = :o"), p)
            await db.execute(text("DELETE FROM regions WHERE org_id = :o"), p)
            await db.execute(text("DELETE FROM zones WHERE org_id = :o"), p)
            await db.execute(text("DELETE FROM users WHERE org_id = :o"), p)
            await db.execute(text("DELETE FROM organizations WHERE id = :o"), p)
            await db.commit()
        await engine.dispose()
