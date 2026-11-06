"""Individual asset tracking, Phase 2: issue / return / abscond / recover / offboard / kit, against the Docker Postgres.

Needs DATABASE_URL on localhost (skipped otherwise). Parallel issue needs real concurrent transactions, so like
test_asset_units_db.py this commits rows for a throwaway organisation (random ids) and deletes them in `finally`.
Single test on purpose: db.session owns one module-level engine bound to one event loop.
"""
import asyncio
import os
from datetime import date, timedelta
from uuid import UUID, uuid4

import pytest

DB_URL = os.getenv("DATABASE_URL", "")


@pytest.mark.skipif("localhost" not in DB_URL and "127.0.0.1" not in DB_URL, reason="requires local test database")
def test_asset_units_phase2():
    asyncio.run(_flow())


async def _flow():
    import httpx
    from sqlalchemy import select, func, text
    from db.session import AsyncSessionLocal, engine
    from server import app
    from models.auth import User
    from models.client import Client
    from models.employee import Employee
    from models.enums import UserRole, EmploymentStatus
    from models.inventory import AssetUnit
    from models.organization import Organization
    from models.site import Site
    from models.user_zone_assignment import UserZoneAssignment
    from models.zone import Zone, Region
    from utils.auth import create_access_token

    org_id, foreign_org = uuid4(), uuid4()
    tag = org_id.hex[:8]
    today = date.today()
    yesterday, future = today - timedelta(days=1), today + timedelta(days=3)

    try:
        # ── fixtures (committed) ──────────────────────────────────────────────
        async with AsyncSessionLocal() as db:
            db.add(Organization(id=org_id, org_id=org_id, name="Units p2 test", slug=f"units2-{org_id}"))
            users = {}
            for key, role in [("admin", UserRole.ADMIN), ("hr", UserRole.HR), ("zm_a", UserRole.ZONE_MANAGER),
                              ("zm_b", UserRole.ZONE_MANAGER), ("zm_none", UserRole.ZONE_MANAGER)]:
                users[key] = User(org_id=org_id, email=f"{key}-{org_id}@example.com", password_hash="unused",
                                  first_name=key, last_name="Test", role=role)
                db.add(users[key])
            zone_a, zone_b = Zone(org_id=org_id, zone_name="Zone A"), Zone(org_id=org_id, zone_name="Zone B")
            db.add_all([zone_a, zone_b])
            await db.flush()
            reg_a = Region(org_id=org_id, zone_id=zone_a.id, region_name="Region A", region_code="DSM")
            reg_a2 = Region(org_id=org_id, zone_id=zone_a.id, region_name="Region A2", region_code="MWZ")
            reg_b = Region(org_id=org_id, zone_id=zone_b.id, region_name="Region B", region_code="ARU")
            db.add_all([reg_a, reg_a2, reg_b])
            await db.flush()
            db.add(UserZoneAssignment(org_id=org_id, user_id=users["zm_a"].id, zone_id=zone_a.id,
                                      assigned_date=today, status="active"))
            db.add(UserZoneAssignment(org_id=org_id, user_id=users["zm_b"].id, zone_id=zone_b.id,
                                      assigned_date=today, status="active"))
            emps = {}
            for n, (key, region) in enumerate([
                ("a", reg_a), ("a2", reg_a2), ("b", reg_b), ("k", reg_a), ("k2", reg_a), ("off", reg_a),
                ("abs", reg_a), ("bt", reg_a), ("noreg", None),
            ]):
                emps[key] = Employee(org_id=org_id, employee_id=f"T{tag}{n}", first_name=f"Guard{key}", last_name="Test",
                                     physical_address="Test address", phone_1=f"07120000{n:02d}",
                                     employment_status=EmploymentStatus.ACTIVE,
                                     region_id=region.id if region else None)
                db.add(emps[key])
            client = Client(org_id=org_id, client_id=f"C{tag}", client_name="Test client")
            db.add(client)
            await db.flush()
            site = Site(org_id=org_id, site_id=f"S{tag}", client_id=client.id, site_name="Test site", region_id=reg_a.id)
            db.add(site)
            await db.commit()
            ids = {k: u.id for k, u in users.items()}
            emp = {k: str(e.id) for k, e in emps.items()}
            site_id = str(site.id)
            zone_a_id = zone_a.id

        def auth(key=None, role=None, org=None, user_id=None):
            claims = {"sub": str(user_id or ids[key]), "org_id": str(org or org_id), "role": role or key}
            return {"Authorization": "Bearer " + create_access_token(claims)}

        admin, hr = auth("admin"), auth("hr")
        zm_a, zm_b, zm_none = auth("zm_a", "zone_manager"), auth("zm_b", "zone_manager"), auth("zm_none", "zone_manager")
        site_manager = auth(role="site_manager", user_id=uuid4())
        foreign_admin = auth(role="admin", org=foreign_org, user_id=uuid4())

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", timeout=60) as client_:
            async def call(method, path, expected, who=admin, **kw):
                r = await client_.request(method, "/api" + path, headers=who, **kw)
                assert r.status_code == expected, (method, path, "expected", expected, "got", r.status_code, r.text)
                return r.json() if r.content else None

            async def unit(code):
                rows = (await call("GET", f"/asset-units?search={code}&page_size=100", 200))["asset_units"]
                live = [u for u in rows if u["unit_code"] == code and u["status"] != "written_off"]
                assert len(live) == 1, (code, rows)
                return live[0]

            async def detail(code):
                return await call("GET", f"/asset-units/{(await unit(code))['id']}", 200)

            async def status_of(code):
                return (await unit(code))["status"]

            def issue(codes, who=admin, holder="a", on=None, kind="employee", **extra):
                holder_id = site_id if kind == "site" else emp[holder]
                return {"holder_type": kind, "holder_id": holder_id, "unit_codes": codes,
                        "issue_date": str(on or today), **extra}

            def ret(entries, on=None, store=None):
                body = {"returns": entries, "return_date": str(on or today)}
                if store:
                    body["receiving_store_id"] = store
                return body

            # ── setup: stores, items, units, kit ──────────────────────────────
            central = await call("POST", "/stores", 201, json={"store_name": "Central"})
            store_a = await call("POST", "/stores", 201, json={"store_name": "Store A", "region_id": str(reg_a.id)})
            store_a2 = await call("POST", "/stores", 201, json={"store_name": "Store A2", "region_id": str(reg_a2.id)})
            store_b = await call("POST", "/stores", 201, json={"store_name": "Store B", "region_id": str(reg_b.id)})
            types = await call("POST", "/asset-types", 201, json={"type_name": f"Type {tag}"})
            base = {"asset_type_id": types["id"], "store_id": central["id"]}
            rifle = await call("POST", "/inventory", 201, json={**base, "item_name": "Rifle", "tracking_mode": "individual", "short_code": "RIF"})
            torch = await call("POST", "/inventory", 201, json={**base, "item_name": "Torch", "initial_count": 10})
            rid = rifle["id"]

            def reg(store, qty):
                return {"item_id": rid, "store_id": store["id"], "quantity": qty, "unit_cost": 1000000}
            r = await call("POST", "/asset-units/register", 201, json=reg(store_a, 8))
            assert r["codes"][0] == "RIF-DSM-0001" and r["codes"][-1] == "RIF-DSM-0008"
            r = await call("POST", "/asset-units/register", 201, json=reg(store_b, 3))
            assert r["codes"] == ["RIF-ARU-0001", "RIF-ARU-0002", "RIF-ARU-0003"]
            r = await call("POST", "/asset-units/register", 201, json=reg(store_a2, 2))
            assert r["codes"] == ["RIF-MWZ-0001", "RIF-MWZ-0002"]
            D = lambda n: f"RIF-DSM-{n:04d}"   # noqa: E731
            A = lambda n: f"RIF-ARU-{n:04d}"   # noqa: E731
            M = lambda n: f"RIF-MWZ-{n:04d}"   # noqa: E731

            # ── roles, validation, lookup ─────────────────────────────────────
            await call("POST", "/asset-units/issue", 403, site_manager, json=issue([D(1)]))
            await call("POST", "/asset-units/return", 403, site_manager, json=ret([{"unit_code": D(1), "condition": "good"}]))
            await call("POST", "/asset-units/abscond", 403, site_manager, json={"unit_codes": [D(1)], "absconded_date": str(today)})
            await call("POST", "/asset-units/issue", 403, zm_none, json=issue([D(1)]))        # no zones
            await call("POST", "/asset-units/issue", 403, zm_b, json=issue([D(1)]))           # guard is in zone A
            await call("POST", "/asset-units/issue", 403, zm_a, json=issue([A(1)], holder="b"))  # guard in zone B
            await call("POST", "/asset-units/issue", 400, admin, json=issue([D(1)], on=future))  # future issue date
            await call("POST", "/asset-units/issue", 400, admin, json={**issue([D(1)]), "holder_type": "robot"})
            await call("POST", "/asset-units/issue", 422, admin, json=issue([]))
            await call("POST", "/asset-units/issue", 400, admin, json=issue([D(1), D(1).lower()]))  # duplicates
            await call("POST", "/asset-units/issue", 400, admin, json=issue([D(1)], issue_condition="shiny"))
            await call("POST", "/asset-units/issue", 404, admin, json={**issue([D(1)]), "holder_id": str(uuid4())})
            await call("POST", "/asset-units/issue", 422, admin, json={k: v for k, v in issue([D(1)]).items() if k != "issue_date"})
            assert await status_of(D(1)) == "in_store"

            rows = await call("POST", "/asset-units/lookup", 200, admin, json={"unit_codes": [D(1), "nope-xx-0001"]})
            assert [(x["unit_code"], x["found"], x["issuable"]) for x in rows] == [(D(1), True, True), ("NOPE-XX-0001", False, False)]
            rows = await call("POST", "/asset-units/lookup", 200, zm_a, json={"unit_codes": [D(1), A(1)]})
            assert [x["found"] for x in rows] == [True, False]                   # zone B unit is invisible to zone A
            await call("POST", "/asset-units/lookup", 403, site_manager, json={"unit_codes": [D(1)]})

            # ── all or nothing, 409 naming codes ──────────────────────────────
            await call("POST", "/asset-units/issue", 404, admin, json=issue([D(1), "RIF-DSM-9999"]))
            assert await status_of(D(1)) == "in_store"                                # nothing half-issued
            r = await call("POST", "/asset-units/issue", 201, admin, json=issue([D(2)], on=today, notes="first"))
            assert r["codes"] == [D(2)] and r["cross_region_codes"] == []
            u2 = r["units"][0]
            assert u2["status"] == "issued" and u2["holder_type"] == "employee" and u2["holder_id"] == emp["a"]
            assert u2["issue_date"] == str(today) and u2["holder_name"] == "Guarda Test"
            body = await call("POST", "/asset-units/issue", 409, admin, json=issue([D(1), D(2)]))
            assert D(2) in body["detail"] and D(1) not in body["detail"]
            assert await status_of(D(1)) == "in_store"
            d2 = await detail(D(2))
            assert [e["event_type"] for e in d2["events"]] == ["registered", "issued"]
            assert d2["events"][-1]["event_date"] == str(today) and d2["events"][-1]["cross_region"] is False

            # ── parallel issue: exactly one winner ────────────────────────────
            results = await asyncio.gather(*[
                client_.post("/api/asset-units/issue", headers=admin, json=issue([D(3)], holder="a" if i % 2 else "a2"))
                for i in range(8)
            ])
            codes = sorted(x.status_code for x in results)
            assert codes == [201] + [409] * 7, [x.text for x in results]
            winner = next(x for x in results if x.status_code == 201).json()["units"][0]
            assert (await unit(D(3)))["holder_id"] == winner["holder_id"]
            assert len((await detail(D(3)))["events"]) == 2                           # registered + exactly one issued

            # overlapping multi-unit requests: one wins both of its units, the loser changes nothing
            ra, rb = await asyncio.gather(
                client_.post("/api/asset-units/issue", headers=admin, json=issue([D(4), D(5)])),
                client_.post("/api/asset-units/issue", headers=admin, json=issue([D(5), D(6)])),
            )
            assert sorted([ra.status_code, rb.status_code]) == [201, 409], (ra.text, rb.text)
            st = {n: await status_of(D(n)) for n in (4, 5, 6)}
            assert (st[4], st[5], st[6]) in {("issued", "issued", "in_store"), ("in_store", "issued", "issued")}, st

            # ── cross-region, zone scope, sites ───────────────────────────────
            r = await call("POST", "/asset-units/issue", 201, admin, json=issue([A(1)]))     # Store B unit -> guard in Region A
            assert r["cross_region_codes"] == [A(1)] and r["units"][0]["store_id"] == store_b["id"]
            assert (await detail(A(1)))["events"][-1]["cross_region"] is True
            await call("POST", "/asset-units/issue", 404, zm_a, json=issue([A(2)]))            # zone B store: not available to zone A
            r = await call("POST", "/asset-units/issue", 201, zm_a, json=issue([M(1)]))      # other region, same zone: allowed + flagged
            assert r["cross_region_codes"] == [M(1)]
            r = await call("POST", "/asset-units/issue", 201, zm_a, json=issue([D(7)]))
            assert r["cross_region_codes"] == []
            r = await call("POST", "/asset-units/issue", 201, hr, json=issue([D(8)], kind="site"))
            assert r["units"][0]["holder_type"] == "site" and r["units"][0]["holder_name"] == "Test site"
            await call("POST", "/asset-units/issue", 403, zm_a, json=issue([M(2)], kind="site"))   # sites: admin/director/hr only
            await call("POST", "/asset-units/return", 403, zm_a, json=ret([{"unit_code": D(8), "condition": "good"}]))  # site-held
            assert await status_of(M(2)) == "in_store" and await status_of(D(8)) == "issued"
            # a guard without a region can be issued to by admins and is never cross-region
            r = await call("POST", "/asset-units/issue", 201, admin, json=issue([M(2)], holder="noreg"))
            assert r["cross_region_codes"] == []
            r = await call("POST", "/asset-units/return", 200, admin, json=ret([{"unit_code": M(2), "condition": "good"}]))
            assert r["units"][0]["store_id"] == store_a2["id"]                                # no region store -> stays where it was

            # ── return: date rules, condition mapping, receiving store ────────
            await call("POST", "/asset-units/return", 400, admin, json=ret([{"unit_code": D(2), "condition": "good"}], on=yesterday))
            await call("POST", "/asset-units/return", 400, admin, json=ret([{"unit_code": D(2), "condition": "good"}], on=future))
            await call("POST", "/asset-units/return", 400, admin, json=ret([{"unit_code": D(2), "condition": "shiny"}]))
            await call("POST", "/asset-units/return", 400, admin, json=ret([{"unit_code": D(2), "unit_id": str(uuid4()), "condition": "good"}]))
            await call("POST", "/asset-units/return", 404, admin, json=ret([{"unit_code": "RIF-DSM-9999", "condition": "good"}]))
            await call("POST", "/asset-units/return", 409, admin, json=ret([{"unit_code": D(1), "condition": "good"}]))   # in store
            assert await status_of(D(2)) == "issued"

            r = await call("POST", "/asset-units/return", 200, zm_a, json=ret([{"unit_code": D(2), "condition": "good", "notes": "ok"}]))
            u = r["units"][0]
            assert u["status"] == "in_store" and u["store_id"] == store_a["id"] and u["holder_id"] is None
            assert u["condition"] == "good" and u["issue_date"] is None
            ev = (await detail(D(2)))["events"][-1]
            assert (ev["event_type"], ev["condition"], ev["event_date"], ev["holder_id"]) == ("returned", "good", str(today), emp["a"])

            r = await call("POST", "/asset-units/return", 200, admin, json=ret([{"unit_code": A(1), "condition": "fair"}], store=store_b["id"]))
            assert r["units"][0]["status"] == "in_store" and r["units"][0]["store_id"] == store_b["id"] and r["units"][0]["condition"] == "fair"

            r = await call("POST", "/asset-units/return", 200, zm_a, json=ret([{"unit_code": M(1), "condition": "damaged"}]))
            u = r["units"][0]
            assert u["status"] == "damaged" and u["condition"] == "poor" and u["store_id"] == store_a["id"]
            assert (await detail(M(1)))["events"][-1]["condition"] == "damaged"             # exact value kept on the event

            await call("POST", "/asset-units/return", 403, zm_a, json=ret([{"unit_code": D(7), "condition": "good"}], store=store_b["id"]))
            await call("POST", "/asset-units/issue", 201, admin, json=issue([A(3)], holder="b"))
            await call("POST", "/asset-units/return", 403, zm_a, json=ret([{"unit_code": A(3), "condition": "good"}]))   # guard in zone B
            await call("POST", "/asset-units/return", 200, zm_b, json=ret([{"unit_code": A(3), "condition": "good"}]))
            assert await status_of(D(7)) == "issued" and await status_of(A(3)) == "in_store"

            r = await call("POST", "/asset-units/return", 200, zm_a, json=ret([{"unit_code": D(7), "condition": "lost"}]))
            u = r["units"][0]
            assert u["status"] == "lost" and u["holder_id"] is None and u["store_id"] == store_a["id"] and u["issue_date"] == str(today)
            assert (await detail(D(7)))["events"][-1]["event_type"] == "marked_lost"

            # a batch maps every condition; one bad entry rejects the whole batch
            r = await call("POST", "/asset-units/register", 201, json=reg(store_a, 4))
            batch = r["codes"]                                                               # DSM-0009 .. 0012
            await call("POST", "/asset-units/issue", 201, admin, json=issue(batch))
            await call("POST", "/asset-units/return", 400, admin, json=ret([
                {"unit_code": batch[0], "condition": "good"}, {"unit_code": batch[1], "condition": "shiny"}]))
            assert await status_of(batch[0]) == "issued"
            await call("POST", "/asset-units/return", 200, admin, json=ret([
                {"unit_code": batch[0], "condition": "good"}, {"unit_code": batch[1], "condition": "fair"},
                {"unit_code": batch[2], "condition": "poor"}, {"unit_code": batch[3], "condition": "lost"}]))
            assert [await status_of(c) for c in batch] == ["in_store", "in_store", "damaged", "lost"]
            assert [(await unit(c))["condition"] for c in batch[:3]] == ["good", "fair", "poor"]

            # ── absconded, recovery, write-off ────────────────────────────────
            await call("POST", "/asset-units/issue", 201, admin, json=issue([batch[0], batch[1]]))
            await call("POST", "/asset-units/abscond", 403, zm_a, json={"unit_codes": [batch[0]], "absconded_date": str(today)})
            await call("POST", "/asset-units/abscond", 403, site_manager, json={"unit_codes": [batch[0]], "absconded_date": str(today)})
            assert await status_of(batch[0]) == "issued"                                   # refused before any write
            await call("POST", "/asset-units/abscond", 409, hr, json={"unit_codes": [batch[2]], "absconded_date": str(today)})  # damaged
            await call("POST", "/asset-units/abscond", 400, hr, json={"unit_codes": [batch[0]], "absconded_date": str(yesterday)})
            r = await call("POST", "/asset-units/abscond", 200, hr, json={"unit_codes": [batch[0]], "absconded_date": str(today), "notes": "ran off"})
            u = r["units"][0]
            assert u["status"] == "absconded" and u["holder_id"] == emp["a"] and u["issue_date"] == str(today)

            await call("POST", "/asset-units/return", 403, zm_a, json=ret([{"unit_code": batch[0], "condition": "good"}]))   # recovery: hr+
            await call("POST", "/asset-units/return", 400, hr, json=ret([{"unit_code": batch[0], "condition": "lost"}]))
            assert await status_of(batch[0]) == "absconded"
            r = await call("POST", "/asset-units/return", 200, hr, json=ret([{"unit_code": batch[0], "condition": "good"}]))
            assert r["units"][0]["status"] == "in_store" and r["units"][0]["holder_id"] is None
            assert [e["event_type"] for e in (await detail(batch[0]))["events"]] == ["registered", "issued", "returned", "issued", "absconded", "recovered"]
            r = await call("POST", "/asset-units/return", 200, hr, json=ret([{"unit_code": D(7), "condition": "poor"}]))   # recover a LOST unit
            assert r["units"][0]["status"] == "damaged" and (await detail(D(7)))["events"][-1]["event_type"] == "recovered"
            await call("POST", "/asset-units/return", 200, hr, json=ret([{"unit_code": batch[3], "condition": "damaged"}]))  # lost batch[3] recovered
            assert await status_of(batch[3]) == "damaged"

            # write-off: not from issued; from lost/absconded it clears the holder
            reason = "Gone for good, written off"
            await call("POST", f"/asset-units/{(await unit(batch[1]))['id']}/write-off", 409, admin, json={"reason": reason})   # issued
            await call("POST", "/asset-units/abscond", 200, hr, json={"unit_codes": [batch[1]], "absconded_date": str(today)})
            r = await call("POST", f"/asset-units/{(await unit(batch[1]))['id']}/write-off", 200, hr, json={"reason": reason})
            assert r["status"] == "written_off" and r["holder_id"] is None and r["events"][-1]["holder_id"] == emp["a"]
            await call("POST", "/asset-units/issue", 201, admin, json=issue([batch[0]]))
            await call("POST", "/asset-units/return", 200, admin, json=ret([{"unit_code": batch[0], "condition": "lost"}]))
            await call("POST", f"/asset-units/{(await unit(batch[0]))['id']}/write-off", 403, zm_a, json={"reason": reason})
            r = await call("POST", f"/asset-units/{(await unit(batch[0]))['id']}/write-off", 200, admin, json={"reason": reason})
            assert r["status"] == "written_off"

            # ── derived counts: registered == sum(unit_counts) ────────────────
            async with AsyncSessionLocal() as db:
                db_counts = dict((await db.execute(
                    select(AssetUnit.status, func.count()).where(AssetUnit.org_id == org_id, AssetUnit.item_id == UUID(rid))
                    .group_by(AssetUnit.status))).all())
                db_total = (await db.execute(select(func.count()).select_from(AssetUnit).where(
                    AssetUnit.org_id == org_id, AssetUnit.item_id == UUID(rid)))).scalar_one()
            item = await call("GET", f"/inventory/{rid}", 200)
            assert {k: v for k, v in item["unit_counts"].items() if v} == db_counts
            assert item["registered_count"] == db_total == sum(item["unit_counts"].values()) == 17
            owned = db_counts.get("in_store", 0) + db_counts.get("issued", 0) + db_counts.get("damaged", 0)
            assert item["current_count"] == owned and item["issued_count"] == db_counts.get("issued", 0)
            assert item["available_count"] == db_counts.get("in_store", 0) and item["written_off_count"] == db_counts.get("written_off", 0)
            assert item["unit_counts"]["lost"] == db_counts.get("lost", 0) and item["unit_counts"]["absconded"] == db_counts.get("absconded", 0)
            assert item["total_value"] == owned * 1000000                                     # same statuses as current_count
            listed = next(i for i in (await call("GET", "/inventory", 200))["items"] if i["id"] == rid)
            assert listed["unit_counts"] == item["unit_counts"] and listed["current_count"] == item["current_count"]
            summary = await call("GET", f"/asset-units/summary?item_id={rid}", 200)
            assert summary["totals_by_status"] == db_counts and summary["total"] == db_total
            t = await call("GET", f"/inventory/{torch['id']}", 200)
            assert t["unit_counts"] is None and (t["current_count"], t["issued_count"], t["written_off_count"]) == (10, 0, 0)

            # ── guard kit: held issued units count; lost/absconded do not ─────
            await call("POST", "/guard-kit", 201, json={"item_id": rid, "is_required": True})
            await call("POST", "/guard-kit", 201, json={"item_id": torch["id"], "is_required": False})

            async def overview(key, who=admin):
                return await call("GET", f"/employees/{emp[key]}/assets/overview", 200, who)

            async def assets_percent(key):
                return (await call("GET", f"/employees/{emp[key]}/completion", 200))["sections"]["assets"]["percent"]

            async def listed_ids(kit_status):
                rows = (await call("GET", f"/employees?kit_status={kit_status}&page_size=100", 200))["employees"]
                return {x["id"] for x in rows}

            ov = await overview("k")
            assert ov["kit_summary"]["issued_required"] == 0 and ov["active_units"] == []
            assert await assets_percent("k") == 0
            assert emp["k"] in await listed_ids("missing_required")
            await call("POST", "/asset-units/issue", 201, admin, json=issue([D(1)], holder="k"))
            ov = await overview("k")
            assert ov["kit_summary"]["issued_required"] == 1 and ov["kit_summary"]["kit_score"] == "1/2"
            assert [(x["unit_code"], x["is_required_kit"], x["issue_date"]) for x in ov["active_units"]] == [(D(1), True, str(today))]
            assert ov["active_issuances"] == []                                           # units are not count issuances
            assert await assets_percent("k") == 100
            assert emp["k"] not in await listed_ids("missing_required") and emp["k"] in await listed_ids("incomplete")
            rifle_row = next(i for i in ov["available_inventory"] if i["item_id"] == rid)
            in_store_total = (await call("GET", f"/asset-units?item_id={rid}&status_filter=in_store&page_size=100", 200))["total"]
            assert rifle_row["tracking_mode"] == "individual" and rifle_row["available_count"] == in_store_total
            assert rifle_row["already_issued_to_employee"] is True
            zone_total = (await call("GET", f"/asset-units?item_id={rid}&status_filter=in_store&page_size=100", 200, zm_a))["total"]
            zov = next(i for i in (await overview("k", zm_a))["available_inventory"] if i["item_id"] == rid)
            assert zov["available_count"] == zone_total < in_store_total                  # zone B stock is not offered to zone A
            await call("GET", f"/employees/{emp['k']}/assets/overview", 403, site_manager)   # site_manager: no access
            await call("GET", f"/employees/{emp['k']}/assets/units", 403, site_manager)

            await call("POST", "/asset-units/abscond", 200, hr, json={"unit_codes": [D(1)], "absconded_date": str(today)})
            ov = await overview("k")
            assert ov["kit_summary"]["issued_required"] == 0 and ov["active_units"] == []   # absconded: not held
            assert [m["item_name"] for m in ov["kit_summary"]["missing_required"]] == ["Rifle"]
            assert await assets_percent("k") == 0 and emp["k"] in await listed_ids("missing_required")
            await call("POST", "/asset-units/return", 200, hr, json=ret([{"unit_code": D(1), "condition": "good"}]))      # recovered
            await call("POST", "/asset-units/issue", 201, admin, json=issue([D(1)], holder="k"))
            await call("POST", "/asset-units/return", 200, admin, json=ret([{"unit_code": D(1), "condition": "lost"}]))
            assert (await overview("k"))["kit_summary"]["issued_required"] == 0 and await assets_percent("k") == 0   # lost: not held
            await call("POST", "/asset-units/return", 200, hr, json=ret([{"unit_code": D(1), "condition": "good"}]))
            await call("POST", "/asset-units/issue", 201, admin, json=issue([D(1)], holder="k"))
            assert await assets_percent("k") == 100 and (await overview("k"))["kit_summary"]["issued_required"] == 1

            # ── bulk items behave exactly as before ───────────────────────────
            tid = torch["id"]
            def torch_counts():
                return call("GET", f"/inventory/{tid}", 200)
            iss = await call("POST", "/issuances", 201, json={"item_id": tid, "issued_to_type": "employee", "issued_to_id": emp["a"],
                                                              "quantity": 2, "issue_date": str(today), "issue_condition": "good"})
            t = await torch_counts()
            assert (t["current_count"], t["issued_count"], t["available_count"], t["unit_counts"]) == (10, 2, 8, None)
            await call("POST", f"/issuances/{iss['id']}/return", 200, json={"quantity_returned": 2, "return_condition": "good"})
            assert (await torch_counts())["issued_count"] == 0

            # ── offboard with units ───────────────────────────────────────────
            r = await call("POST", "/asset-units/register", 201, json=reg(store_a, 6))
            o = r["codes"]                                                                # DSM-0013 .. 0018
            await call("POST", "/asset-units/issue", 201, admin, json=issue(o[0:3], holder="off"))
            await call("POST", f"/employees/{emp['off']}/assets/issue", 201, json={"item_id": tid, "quantity": 1})

            async def employee_status(key):
                return (await call("GET", f"/employees/{emp[key]}", 200))["employment_status"]

            off_body = {"departure_reason": "resigned", "last_working_date": str(today)}
            unit_id = lambda code: str(  # noqa: E731
                next(u for u in held if u["unit_code"] == code)["unit_id"])
            held = await call("GET", f"/employees/{emp['off']}/assets/units", 200)
            assert [h["unit_code"] for h in held] == o[0:3]
            await call("POST", f"/employees/{emp['off']}/offboard", 403, zm_a, json={
                **off_body, "unit_returns": [{"unit_id": unit_id(o[0]), "condition": "good"}]})
            assert await employee_status("off") == "active" and [await status_of(c) for c in o[0:3]] == ["issued"] * 3
            await call("POST", f"/employees/{emp['off']}/offboard", 400, admin, json={
                **off_body, "unit_return_date": str(yesterday), "unit_returns": [{"unit_id": unit_id(o[0]), "condition": "good"}]})
            await call("POST", f"/employees/{emp['off']}/offboard", 404, admin, json={     # held by another guard
                **off_body, "unit_returns": [{"unit_id": str((await unit(D(1)))["id"]), "condition": "good"}]})
            await call("POST", f"/employees/{emp['off']}/offboard", 409, admin, json={     # not issued at all
                **off_body, "unit_returns": [{"unit_id": str((await unit(o[5]))["id"]), "condition": "good"}]})
            await call("POST", f"/employees/{emp['off']}/offboard", 404, admin, json={
                **off_body, "unit_returns": [{"unit_id": unit_id(o[0]), "condition": "good"}],
                "unit_absconded": [{"unit_id": str(uuid4())}]})
            assert await employee_status("off") == "active" and [await status_of(c) for c in o[0:3]] == ["issued"] * 3
            assert (await overview("off"))["active_issuances"][0]["quantity_outstanding"] == 1     # bulk side untouched too
            off = await call("POST", f"/employees/{emp['off']}/offboard", 200, hr, json={
                **off_body, "unit_returns": [{"unit_id": unit_id(o[0]), "condition": "good"}],
                "unit_absconded": [{"unit_id": unit_id(o[1]), "notes": "kept the rifle"}]})
            assert (off["units_returned"], off["units_absconded"], off["units_outstanding"]) == (1, 1, 1)
            assert off["assets_outstanding"] == 1                                                 # the torch is still out
            assert [await status_of(c) for c in o[0:3]] == ["in_store", "absconded", "issued"]
            assert (await unit(o[1]))["holder_id"] == emp["off"] and await employee_status("off") == "resigned"

            await call("POST", "/asset-units/issue", 201, admin, json=issue(o[3:5], holder="abs"))
            await call("POST", f"/employees/{emp['abs']}/assets/issue", 201, json={"item_id": tid, "quantity": 1})
            absc = {"departure_reason": "absconded", "last_working_date": str(today)}
            await call("POST", f"/employees/{emp['abs']}/offboard", 403, zm_a, json=absc)        # auto-abscond needs hr+
            assert await employee_status("abs") == "active" and [await status_of(c) for c in o[3:5]] == ["issued"] * 2
            off = await call("POST", f"/employees/{emp['abs']}/offboard", 200, hr, json=absc)
            assert (off["units_absconded"], off["units_returned"], off["units_outstanding"]) == (2, 0, 0)
            assert [await status_of(c) for c in o[3:5]] == ["absconded"] * 2 and await employee_status("abs") == "absconded"
            assert (await unit(o[3]))["holder_id"] == emp["abs"]
            t = await torch_counts()                                                              # bulk abscond path unchanged
            assert (t["current_count"], t["issued_count"], t["written_off_count"]) == (9, 1, 1)

            # ── bulk-return endpoint with units ───────────────────────────────
            await call("POST", "/asset-units/issue", 201, admin, json=issue([o[5]], holder="bt"))
            await call("POST", f"/employees/{emp['bt']}/assets/issue", 201, json={"item_id": tid, "quantity": 2})
            bt_torch = (await overview("bt"))["active_issuances"][0]["issuance_id"]
            bt_unit = str((await unit(o[5]))["id"])
            br = f"/employees/{emp['bt']}/assets/bulk-return"
            await call("POST", br, 400, json={"unit_returns": [{"unit_id": bt_unit, "condition": "good"}]})   # date required
            await call("POST", br, 403, zm_a, json={                                      # zone manager cannot abscond: nothing changes
                "returns": [{"issuance_id": bt_torch, "quantity_returned": 1, "return_condition": "good"}],
                "unit_absconded": [{"unit_id": bt_unit}], "unit_return_date": str(today)})
            ov = await overview("bt")
            assert ov["active_issuances"][0]["quantity_outstanding"] == 2 and await status_of(o[5]) == "issued"
            await call("POST", br, 403, site_manager, json={"unit_returns": [{"unit_id": bt_unit, "condition": "good"}], "unit_return_date": str(today)})
            r = await call("POST", br, 200, zm_a, json={
                "returns": [{"issuance_id": bt_torch, "quantity_returned": 1, "return_condition": "good"}],
                "unit_returns": [{"unit_id": bt_unit, "condition": "fair"}], "unit_return_date": str(today)})
            assert r["units_returned"] == 1 and await status_of(o[5]) == "in_store"
            assert (await overview("bt"))["active_issuances"][0]["quantity_outstanding"] == 1
            t = await torch_counts()
            assert (t["current_count"], t["issued_count"], t["written_off_count"]) == (9, 2, 1)   # emp_off 1 + emp_bt 1 still out

            # ── org isolation ─────────────────────────────────────────────────
            await call("POST", "/asset-units/issue", 404, foreign_admin, json=issue([D(2)]))         # unknown employee in that org
            await call("POST", "/asset-units/return", 404, foreign_admin, json=ret([{"unit_id": bt_unit, "condition": "good"}]))
            await call("POST", "/asset-units/abscond", 404, foreign_admin, json={"unit_codes": [D(2)], "absconded_date": str(today)})
            rows = await call("POST", "/asset-units/lookup", 200, foreign_admin, json={"unit_codes": [D(2)]})
            assert rows[0]["found"] is False
            assert (await call("GET", f"/asset-units?holder_id={emp['k']}", 200, foreign_admin))["total"] == 0
            await call("GET", f"/employees/{emp['k']}/assets/units", 404, foreign_admin)
            held_by_k = await call("GET", f"/asset-units?holder_id={emp['k']}&status_filter=issued", 200)
            assert held_by_k["total"] == 1 and held_by_k["asset_units"][0]["holder_name"] == "Guardk Test"
    finally:
        async with AsyncSessionLocal() as db:
            p = {"o": org_id}
            await db.execute(text("DELETE FROM asset_unit_events WHERE org_id = :o"), p)
            await db.execute(text("UPDATE asset_units SET replaces_unit_id = NULL WHERE org_id = :o"), p)
            await db.execute(text("DELETE FROM asset_units WHERE org_id = :o"), p)
            await db.execute(text("DELETE FROM asset_unit_counters WHERE org_id = :o"), p)
            for table in ("inventory_issuances", "inventory_transactions", "written_off_register", "guard_kit_items"):
                await db.execute(text(f"DELETE FROM {table} WHERE org_id = :o"), p)
            await db.execute(text("DELETE FROM inventory_items WHERE org_id = :o"), p)
            await db.execute(text("DELETE FROM asset_types WHERE org_id = :o"), p)
            await db.execute(text("DELETE FROM stores WHERE org_id = :o"), p)
            await db.execute(text("DELETE FROM employee_status_history WHERE employee_id IN (SELECT id FROM employees WHERE org_id = :o)"), p)
            await db.execute(text("DELETE FROM employee_site_allocations WHERE employee_id IN (SELECT id FROM employees WHERE org_id = :o)"), p)
            await db.execute(text("DELETE FROM employees WHERE org_id = :o"), p)
            await db.execute(text("DELETE FROM sites WHERE org_id = :o"), p)
            await db.execute(text("DELETE FROM clients WHERE org_id = :o"), p)
            await db.execute(text("DELETE FROM user_zone_assignments WHERE org_id = :o"), p)
            await db.execute(text("DELETE FROM regions WHERE org_id = :o"), p)
            await db.execute(text("DELETE FROM zones WHERE org_id = :o"), p)
            await db.execute(text("DELETE FROM users WHERE org_id = :o"), p)
            await db.execute(text("DELETE FROM organizations WHERE id = :o"), p)
            await db.commit()
        await engine.dispose()
