"""Individual asset tracking, Phase 3 (backend): code-level report, totals that include units, unit detail/search,
label feed. Runs against the Docker Postgres through the real app (httpx ASGI).

Needs DATABASE_URL on localhost (skipped otherwise). Like the other asset-unit DB tests it commits rows for throwaway
organisations (random ids) and deletes them in `finally`. Single test on purpose: db.session owns one module-level
engine bound to one event loop.

Fixture map (rifle = individual item RIF, torch = bulk item, rows are guards unless noted):
  zone A: region DSM (store A), region MWZ (store A2);  zone B: region ARU (store B);  central store: no region.
  a (active, DSM)  holds D1 D2 + A1 (a zone-B unit) and 2 torches;   r (rehired, DSM) holds D3
  f (DSM, resigned after issue) holds D4;  fb (ARU, resigned) holds A2;  b (ARU, active) holds A3
  site (DSM) holds D7;  x (DSM): D5 absconded, D6 / A4 / C1 lost (store A / store B / central), D8 returned damaged
"""
import asyncio
import os
from datetime import date, timedelta
from uuid import UUID, uuid4

import pytest

DB_URL = os.getenv("DATABASE_URL", "")


@pytest.mark.skipif("localhost" not in DB_URL and "127.0.0.1" not in DB_URL, reason="requires local test database")
def test_asset_unit_reports_phase3():
    asyncio.run(_flow())


async def _flow():
    import httpx
    from sqlalchemy import text
    from db.session import AsyncSessionLocal, engine
    from server import app
    from models.auth import User
    from models.client import Client
    from models.employee import Employee
    from models.enums import UserRole, EmploymentStatus
    from models.organization import Organization
    from models.site import Site
    from models.user_zone_assignment import UserZoneAssignment
    from models.zone import Zone, Region
    from utils.auth import create_access_token

    org_id, foreign_org = uuid4(), uuid4()
    tag = org_id.hex[:8]
    today = date.today()
    orgs = [org_id, foreign_org]

    try:
        # ── fixtures (committed) ──────────────────────────────────────────────
        async with AsyncSessionLocal() as db:
            db.add(Organization(id=org_id, org_id=org_id, name="Units p3 test", slug=f"units3-{org_id}"))
            db.add(Organization(id=foreign_org, org_id=foreign_org, name="Units p3 foreign", slug=f"units3f-{foreign_org}"))
            users = {}
            for key, role in [("admin", UserRole.ADMIN), ("hr", UserRole.HR), ("zm_a", UserRole.ZONE_MANAGER),
                              ("zm_b", UserRole.ZONE_MANAGER), ("zm_none", UserRole.ZONE_MANAGER)]:
                users[key] = User(org_id=org_id, email=f"{key}-{org_id}@example.com", password_hash="unused",
                                  first_name=key, last_name="Test", role=role)
                db.add(users[key])
            users["foreign_admin"] = User(org_id=foreign_org, email=f"fadmin-{foreign_org}@example.com", password_hash="unused",
                                          first_name="foreign", last_name="Admin", role=UserRole.ADMIN)
            db.add(users["foreign_admin"])      # created_by / actor_id are foreign keys to users: the actor must exist
            zone_a, zone_b = Zone(org_id=org_id, zone_name="Zone A"), Zone(org_id=org_id, zone_name="Zone B")
            zone_f = Zone(org_id=foreign_org, zone_name="Zone F")
            db.add_all([zone_a, zone_b, zone_f])
            await db.flush()
            reg_a = Region(org_id=org_id, zone_id=zone_a.id, region_name="Region A", region_code="DSM")
            reg_a2 = Region(org_id=org_id, zone_id=zone_a.id, region_name="Region A2", region_code="MWZ")
            reg_b = Region(org_id=org_id, zone_id=zone_b.id, region_name="Region B", region_code="ARU")
            reg_f = Region(org_id=foreign_org, zone_id=zone_f.id, region_name="Region F", region_code="DSM")  # same code as ours
            db.add_all([reg_a, reg_a2, reg_b, reg_f])
            await db.flush()
            for key, zone in (("zm_a", zone_a), ("zm_b", zone_b)):
                db.add(UserZoneAssignment(org_id=org_id, user_id=users[key].id, zone_id=zone.id,
                                          assigned_date=today, status="active"))
            emps = {}
            for n, (key, region, status, org) in enumerate([
                ("a", reg_a, EmploymentStatus.ACTIVE, org_id), ("r", reg_a, EmploymentStatus.REHIRED, org_id),
                ("f", reg_a, EmploymentStatus.ACTIVE, org_id), ("fb", reg_b, EmploymentStatus.ACTIVE, org_id),
                ("b", reg_b, EmploymentStatus.ACTIVE, org_id), ("x", reg_a, EmploymentStatus.ACTIVE, org_id),
                ("foreign", reg_f, EmploymentStatus.ACTIVE, foreign_org),
            ]):
                emps[key] = Employee(org_id=org, employee_id=f"T{tag}{n}", first_name=f"Guard{key}", last_name="Test",
                                     physical_address="Test address", phone_1=f"07130000{n:02d}", guard_no=f"G{key}{tag}",
                                     employment_status=status, region_id=region.id)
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
            za, zb, zf = str(zone_a.id), str(zone_b.id), str(zone_f.id)
            ra, ra2, rb = str(reg_a.id), str(reg_a2.id), str(reg_b.id)
            foreign_region = str(reg_f.id)

        def auth(key=None, role=None, org=None, user_id=None):
            claims = {"sub": str(user_id or ids[key]), "org_id": str(org or org_id), "role": role or key}
            return {"Authorization": "Bearer " + create_access_token(claims)}

        admin, hr = auth("admin"), auth("hr")
        zm_a, zm_b, zm_none = auth("zm_a", "zone_manager"), auth("zm_b", "zone_manager"), auth("zm_none", "zone_manager")
        site_manager = auth(role="site_manager", user_id=uuid4())
        foreign_admin = auth(role="admin", org=foreign_org, user_id=ids["foreign_admin"])

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", timeout=120) as client_:
            async def call(method, path, expected, who=admin, **kw):
                r = await client_.request(method, "/api" + path, headers=who, **kw)
                assert r.status_code == expected, f"{method} {path} expected {expected} got {r.status_code}: {r.text}"
                return r.json() if r.content else None

            D = lambda n: f"RIF-DSM-{n:04d}"   # noqa: E731
            A = lambda n: f"RIF-ARU-{n:04d}"   # noqa: E731
            M = lambda n: f"RIF-MWZ-{n:04d}"   # noqa: E731

            def issue(codes, holder="a", kind="employee"):
                holder_id = site_id if kind == "site" else emp[holder]
                return {"holder_type": kind, "holder_id": holder_id, "unit_codes": codes, "issue_date": str(today)}

            def ret(code, condition):
                return {"returns": [{"unit_code": code, "condition": condition}], "return_date": str(today)}

            # ── setup ─────────────────────────────────────────────────────────
            central = await call("POST", "/stores", 201, json={"store_name": "Central"})      # created first: GET /store returns it
            store_a = await call("POST", "/stores", 201, json={"store_name": "Store A", "region_id": ra})
            store_a2 = await call("POST", "/stores", 201, json={"store_name": "Store A2", "region_id": ra2})
            store_b = await call("POST", "/stores", 201, json={"store_name": "Store B", "region_id": rb})
            types = await call("POST", "/asset-types", 201, json={"type_name": f"Type {tag}"})
            base = {"asset_type_id": types["id"], "store_id": central["id"]}
            rifle = await call("POST", "/inventory", 201, json={**base, "item_name": "Rifle", "tracking_mode": "individual", "short_code": "RIF"})
            baton = await call("POST", "/inventory", 201, json={**base, "item_name": "Baton", "tracking_mode": "individual", "short_code": "BAT"})
            torch = await call("POST", "/inventory", 201, json={**base, "item_name": "Torch", "initial_count": 10})
            rid, tid = rifle["id"], torch["id"]

            def reg(store, qty, **extra):
                return {"item_id": rid, "store_id": store["id"], "quantity": qty, "unit_cost": 1000000, **extra}
            await call("POST", "/asset-units/register", 201, json=reg(store_a, 10, size="L"))                       # DSM 1-10
            await call("POST", "/asset-units/register", 201, json=reg(central, 3, series_region_code="DSM"))        # DSM 11-13
            await call("POST", "/asset-units/register", 201, json=reg(store_b, 4))                                  # ARU 1-4
            await call("POST", "/asset-units/register", 201, json=reg(store_a2, 2))                                 # MWZ 1-2

            # a foreign org with the SAME codes (RIF-DSM-0001): nothing of it may ever show up in our numbers
            f_types = await call("POST", "/asset-types", 201, foreign_admin, json={"type_name": f"FType {tag}"})
            f_store = await call("POST", "/stores", 201, foreign_admin, json={"store_name": "F Store", "region_id": foreign_region})
            f_item = await call("POST", "/inventory", 201, foreign_admin, json={
                "asset_type_id": f_types["id"], "store_id": f_store["id"], "item_name": "Rifle", "tracking_mode": "individual", "short_code": "RIF"})
            f_units = await call("POST", "/asset-units/register", 201, foreign_admin, json={
                "item_id": f_item["id"], "store_id": f_store["id"], "quantity": 2, "unit_cost": 5000000})
            assert f_units["codes"][0] == "RIF-DSM-0001"
            await call("POST", "/asset-units/issue", 201, foreign_admin, json={
                "holder_type": "employee", "holder_id": emp["foreign"], "unit_codes": f_units["codes"][:1], "issue_date": str(today)})

            # ── issue / return / abscond ──────────────────────────────────────
            await call("POST", "/asset-units/issue", 201, json=issue([D(1), D(2), A(1)], "a"))
            await call("POST", "/asset-units/issue", 201, json=issue([D(3)], "r"))
            await call("POST", "/asset-units/issue", 201, json=issue([D(4)], "f"))
            await call("POST", "/asset-units/issue", 201, json=issue([A(2)], "fb"))
            await call("POST", "/asset-units/issue", 201, json=issue([A(3)], "b"))
            await call("POST", "/asset-units/issue", 201, json=issue([D(7)], kind="site"))
            await call("POST", "/asset-units/issue", 201, json=issue([D(5), D(6), A(4), D(11)], "x"))
            await call("POST", "/asset-units/abscond", 200, hr, json={"unit_codes": [D(5)], "absconded_date": str(today), "notes": "ran off"})
            for code in (D(6), A(4), D(11)):
                await call("POST", "/asset-units/return", 200, json=ret(code, "lost"))
            await call("POST", "/asset-units/issue", 201, json=issue([D(8)], "a"))
            await call("POST", "/asset-units/return", 200, json=ret(D(8), "poor"))                                  # -> damaged, store A
            await call("POST", "/issuances", 201, json={"item_id": tid, "issued_to_type": "employee", "issued_to_id": emp["a"],
                                                        "quantity": 2, "issue_date": str(today), "issue_condition": "good"})
            async with AsyncSessionLocal() as db:                       # f and fb leave after being issued units
                for key in ("f", "fb"):
                    leaver = await db.get(Employee, UUID(emp[key]))
                    leaver.employment_status = EmploymentStatus.RESIGNED
                await db.commit()

            # ── reconciliation report: grouping ───────────────────────────────
            async def report(who=admin, expected=200, zone=za, region=None, items=None, fmt="json"):
                body = {"item_ids": items or [rid, tid], "format": fmt}
                if zone:
                    body["zone_id"] = zone
                if region:
                    body["region_id"] = region
                r = await client_.post("/api/reports/employee-assets", headers=who, json=body)
                assert r.status_code == expected, (zone, region, expected, r.status_code, r.text)
                return r.json() if fmt == "json" and expected == 200 else r

            data = await report()
            rows = {e["employee_id"]: e for e in data["employees"]}
            assert emp["a"] in rows and emp["r"] in rows and emp["x"] in rows
            assert emp["f"] not in rows and emp["b"] not in rows and emp["fb"] not in rows         # f is a former employee, b is zone B
            a_rifle = rows[emp["a"]]["assets"][rid]
            assert [u["code"] for u in a_rifle["unit_codes"]] == [A(1), D(1), D(2)]                  # sorted, includes the zone-B unit
            assert [u["size"] for u in a_rifle["unit_codes"]] == [None, "L", "L"]
            assert a_rifle["quantity"] == 3 and a_rifle["has_asset"] and a_rifle["issue_date"] == str(today)
            assert rows[emp["a"]]["assets"][tid]["quantity"] == 2 and "unit_codes" not in rows[emp["a"]]["assets"][tid]   # bulk stays a count
            assert [u["code"] for u in rows[emp["r"]]["assets"][rid]["unit_codes"]] == [D(3)]          # rehired counts as current
            assert rows[emp["x"]]["assets"][rid] == {"item_name": "Rifle", "has_asset": False, "quantity": 0,
                                                     "unit_codes": [], "issue_date": None}           # D5 absconded, D6/A4/C1 lost: not held
            assert (rows[emp["a"]]["assets_held_count"], rows[emp["a"]]["assets_missing_count"]) == (2, 0)
            per = {p["item_id"]: p for p in data["summary"]["per_item"]}
            assert (per[rid]["tracking_mode"], per[rid]["employees_with_item"], per[rid]["total_outstanding_qty"]) == ("individual", 2, 4)
            assert (per[rid]["former_employee_units"], per[rid]["lost_units"], per[rid]["absconded_units"]) == (1, 1, 1)
            assert (per[tid]["tracking_mode"], per[tid]["total_outstanding_qty"], per[tid]["former_employee_units"]) == ("bulk", 2, 0)
            # held units of D7 (a site) and D8 (damaged) are in no employee row
            all_codes = {u["code"] for e in data["employees"] for u in e["assets"][rid]["unit_codes"]}
            assert all_codes == {A(1), D(1), D(2), D(3)}

            # section: issued to former employees (holder's zone), separate from the main rows
            assert [(f["employee_id"], f["employment_status"]) for f in data["former_employee_units"]] == [(emp["f"], "resigned")]
            assert [(u["unit_code"], u["item_name"], u["size"]) for u in data["former_employee_units"][0]["units"]] == [(D(4), "Rifle", "L")]
            # section: lost placed by the store's zone, absconded by the holder's zone
            lost = {u["unit_code"]: u for u in data["lost_absconded_units"]}
            assert set(lost) == {D(5), D(6)}                                  # A4 is lost in store B (zone B), C1 in the central store (no zone)
            assert (lost[D(5)]["status"], lost[D(5)]["holder_name"], lost[D(5)]["event_date"]) == ("absconded", "Guardx Test", str(today))
            assert (lost[D(6)]["status"], lost[D(6)]["holder_name"], lost[D(6)]["store_name"]) == ("lost", None, "Store A")
            assert lost[D(6)]["zone_name"] == "Zone A" and lost[D(6)]["region_name"] == "Region A"

            zb_data = await report(zone=zb)                                   # zone B: b's unit, fb is former, A4 lost in store B
            zb_rows = {e["employee_id"]: e for e in zb_data["employees"]}
            assert [u["code"] for u in zb_rows[emp["b"]]["assets"][rid]["unit_codes"]] == [A(3)]
            assert emp["a"] not in zb_rows                                    # a is a zone-A guard even though A1 is a zone-B unit
            assert [(f["employee_id"], [u["unit_code"] for u in f["units"]]) for f in zb_data["former_employee_units"]] == [(emp["fb"], [A(2)])]
            assert {u["unit_code"] for u in zb_data["lost_absconded_units"]} == {A(4)}
            assert D(11) not in {u["unit_code"] for d in (data, zb_data) for u in d["lost_absconded_units"]}   # central: in no zone

            narrow = await report(region=ra2)                                 # region narrows every section
            assert narrow["employees"] == [] and narrow["former_employee_units"] == [] and narrow["lost_absconded_units"] == []
            same = await report(region=ra)                                    # region A holds every zone-A guard
            assert same["former_employee_units"] == data["former_employee_units"] and same["lost_absconded_units"] == data["lost_absconded_units"]
            only_bulk = await report(items=[tid])                             # no individual item selected: no unit sections
            assert only_bulk["former_employee_units"] == [] and only_bulk["lost_absconded_units"] == []
            only_rifle = await report(items=[rid])
            assert [p["tracking_mode"] for p in only_rifle["summary"]["per_item"]] == ["individual"]

            # ── report: roles and scope ───────────────────────────────────────
            zm_data = await report(zm_a)
            assert zm_data["employees"] == data["employees"] and zm_data["former_employee_units"] == data["former_employee_units"]
            assert zm_data["lost_absconded_units"] == data["lost_absconded_units"]                    # ZM sees a zone-B unit held by their guard
            assert [e["employee_id"] for e in (await report(zm_b, zone=zb))["employees"]] == [e["employee_id"] for e in zb_data["employees"]]
            await report(zm_a, 403, zone=zb)                                  # other zone
            await report(zm_a, 403, zone=None, region=rb)                     # region of another zone
            await report(zm_b, 403, zone=za)
            await report(zm_none, 403, zone=za)                               # no zones assigned
            await report(site_manager, 403)                                   # whole endpoint, not just the unit parts
            await report(site_manager, 403, fmt="csv")
            await report(site_manager, 403, zone=zb)
            await report(foreign_admin, 404, zone=za)                         # another org's zone does not exist for them
            f_report = await report(foreign_admin, zone=zf, items=[f_item["id"]])
            assert [u["code"] for e in f_report["employees"] for u in e["assets"][f_item["id"]]["unit_codes"]] == ["RIF-DSM-0001"]
            assert f_report["former_employee_units"] == [] and f_report["lost_absconded_units"] == []
            await report(foreign_admin, 404, zone=zf, items=[rid])            # our item is unknown to them

            csv_resp = await report(hr, fmt="csv")
            body = csv_resp.text.lstrip("﻿")
            assert f"Yes - 3: {A(1)}, {D(1)} (L), {D(2)} (L)" in body.replace('"', "")
            assert "Issued to former employees" in body and "Lost and absconded units" in body
            assert D(4) in body and D(5) in body and D(6) in body and A(4) not in body and "RIF-DSM-0011" not in body

            # ── issuances summary includes units ──────────────────────────────
            async def summary(who=admin, expected=200, path="/issuances/paginated", **params):
                r = await client_.get("/api" + path, headers=who, params={"page_size": 100, **params})
                assert r.status_code == expected, (path, params, r.status_code, r.text)
                return r.json()["summary"] if expected == 200 else r.json()

            s = await summary()
            assert s["unit_outstanding"] == 8 and float(s["unit_value_outstanding"]) == 8000000.0       # D1 D2 A1 D3 D4 A2 A3 D7
            assert s["total_outstanding"] == 8 + 2 and (s["total_issued"], s["total_returned"]) == (2, 0)  # bulk-only columns unchanged
            assert float(s["total_value_outstanding"]) == 8000000.0                                      # the torch has no cost
            assert (await summary(path="/issuances"))["unit_outstanding"] == 8
            assert (await summary(zone_id=za))["unit_outstanding"] == 6                                  # holders a, r, f and the site
            assert (await summary(zone_id=zb))["unit_outstanding"] == 2                                  # fb, b
            assert (await summary(region_id=ra2))["unit_outstanding"] == 0
            assert (await summary(issued_to_type="site"))["unit_outstanding"] == 1
            assert (await summary(issued_to_type="employee"))["unit_outstanding"] == 7
            assert (await summary(item_id=rid))["unit_outstanding"] == 8
            assert (await summary(item_id=tid))["unit_outstanding"] == 0
            assert (await summary(asset_type_id=types["id"]))["unit_outstanding"] == 8
            assert (await summary(return_status="returned"))["unit_outstanding"] == 0
            assert (await summary(return_status="absconded"))["unit_outstanding"] == 1                    # D5
            assert (await summary(return_status="lost"))["unit_outstanding"] == 3                         # D6, A4, C1
            assert (await summary(return_status="lost", zone_id=za))["unit_outstanding"] == 1             # lost: by the store's zone
            assert (await summary(status_filter="partially_returned"))["unit_outstanding"] == 0
            assert (await summary(date_from=str(today + timedelta(days=2))))["unit_outstanding"] == 0
            assert (await summary(date_to=str(today)))["unit_outstanding"] == 8
            zs = await summary(zm_a)
            assert (zs["unit_outstanding"], zs["total_outstanding"]) == (6, 8)                            # only units held in zone A
            assert (await summary(zm_b))["unit_outstanding"] == 2
            assert (await summary(zm_none))["unit_outstanding"] == 0
            await summary(zm_a, 400, date_from=str(today), date_to=str(today - timedelta(days=1)))        # existing validation still applies
            await summary(site_manager, 403)                                  # site_manager: the /api gate allows GET on 7 resources only
            fs = await summary(foreign_admin)
            assert (fs["unit_outstanding"], float(fs["unit_value_outstanding"])) == (1, 5000000.0)        # only their own unit

            # ── dashboard counter ─────────────────────────────────────────────
            dash = lambda who: call("GET", "/dashboard", 200, who)    # noqa: E731
            assert (await dash(admin))["stats"]["outstanding_assets"] == 2 + 8
            assert (await dash(zm_a))["stats"]["outstanding_assets"] == 2 + 6                             # bulk is org-wide today, units are scoped
            await call("GET", "/dashboard", 403, site_manager)
            assert (await dash(foreign_admin))["stats"]["outstanding_assets"] == 1

            # ── store totals ──────────────────────────────────────────────────
            st = await call("GET", "/store", 200)                                    # the first store: Central (torch 10 + 3 rifles)
            assert st["id"] == central["id"]
            assert (st["total_item_types"], st["total_units"], st["total_issued"]) == (2, 10 + 2, 2)    # torch + rifle; C2 C3 in store, C1 lost
            assert st["total_value"] == 2000000.0 and (st["lost_units"], st["absconded_units"]) == (1, 0)
            zst = await call("GET", "/store", 200, zm_a)                             # central is in no zone: bulk figures only
            assert (zst["total_units"], zst["total_issued"], zst["lost_units"], zst["total_value"]) == (10, 2, 0, 0)
            await call("GET", "/store", 403, site_manager)

            stores = {s_["id"]: s_ for s_ in await call("GET", "/stores", 200)}
            sa, sb = stores[store_a["id"]], stores[store_b["id"]]
            assert (sa["unit_count"], sa["owned_unit_count"], sa["issued_unit_count"]) == (10, 8, 5)     # D1-4 D7 issued, D8 damaged, D9 D10 in store
            assert (sa["lost_unit_count"], sa["absconded_unit_count"], sa["unit_value"]) == (1, 1, 8000000.0)
            assert (sb["unit_count"], sb["owned_unit_count"], sb["issued_unit_count"], sb["lost_unit_count"]) == (4, 3, 3, 1)
            assert stores[central["id"]]["lost_unit_count"] == 1 and stores[central["id"]]["owned_unit_count"] == 2
            zones_seen = {s_["store_name"] for s_ in (await call("GET", "/stores", 200, zm_a))}
            assert zones_seen == {"Store A", "Store A2"}
            assert await call("GET", "/stores", 200, zm_none) == []
            await call("GET", "/stores", 403, site_manager)
            assert {s_["store_name"] for s_ in await call("GET", "/stores", 200, foreign_admin)} == {"F Store"}

            # ── unit page: events with names, search by code ──────────────────
            d1 = await call("GET", f"/asset-units/by-code/{D(1).lower()}", 200)             # case-insensitive
            assert d1["unit_code"] == D(1) and d1["replaces_chain"] == [] and d1["replaced_by"] is None
            assert [e["event_type"] for e in d1["events"]] == ["registered", "issued"]
            assert d1["events"][0]["store_name"] == "Store A" and d1["events"][0]["holder_name"] is None
            assert (d1["events"][1]["holder_name"], d1["events"][1]["store_name"]) == ("Guarda Test", "Store A")
            assert d1["holder_name"] == "Guarda Test" and d1["size"] == "L" and d1["status"] == "issued"
            assert (await call("GET", f"/asset-units/{d1['id']}", 200))["events"] == d1["events"]       # same payload by id
            d5 = await call("GET", f"/asset-units/by-code/{D(5)}", 200)
            assert [e["event_type"] for e in d5["events"]] == ["registered", "issued", "absconded"] and d5["events"][-1]["notes"] == "ran off"
            await call("GET", f"/asset-units/by-code/{D(1)}", 200, zm_a)
            await call("GET", f"/asset-units/by-code/{A(1)}", 404, zm_a)                    # zone-B store: looks like "not found"
            await call("GET", f"/asset-units/by-code/{D(1)}", 404, zm_b)
            await call("GET", f"/asset-units/by-code/{D(1)}", 404, zm_none)
            await call("GET", f"/asset-units/{(await call('GET', f'/asset-units/by-code/{A(1)}', 200))['id']}", 403, zm_a)
            await call("GET", f"/asset-units/by-code/{D(1)}", 403, site_manager)
            await call("GET", "/asset-units/by-code/RIF-DSM-9999", 404)
            f_d1 = await call("GET", f"/asset-units/by-code/{D(1)}", 200, foreign_admin)                 # their own RIF-DSM-0001
            assert (f_d1["org_id"], f_d1["holder_name"], f_d1["id"] == d1["id"]) == (str(foreign_org), "Guardforeign Test", False)
            await call("GET", f"/asset-units/by-code/{D(5)}", 404, foreign_admin)                        # we have a D5, they do not

            # ── label feed ────────────────────────────────────────────────────
            async def labels(who=admin, expected=200, **params):
                r = await client_.get("/api/asset-units/labels", headers=who, params=params)
                assert r.status_code == expected, (params, r.status_code, r.text)
                return r.json()

            rng = await labels(item_id=rid, series_region_code="dsm", serial_from=1, serial_to=3)
            assert [(l["unit_code"], l["item_name"], l["short_code"], l["size"], l["status"], l["store_name"]) for l in rng["labels"]] == [
                (D(1), "Rifle", "RIF", "L", "issued", "Store A"), (D(2), "Rifle", "RIF", "L", "issued", "Store A"),
                (D(3), "Rifle", "RIF", "L", "issued", "Store A")]
            assert (rng["total"], rng["limit"], rng["truncated"]) == (3, 500, False)
            assert (await labels(item_id=rid))["total"] == 19                          # 10 + 3 + 4 + 2
            assert (await labels(item_id=rid, store_id=store_b["id"], status_filter="lost"))["total"] == 1
            assert {l["unit_code"] for l in (await labels(search="RIF-MWZ"))["labels"]} == {M(1), M(2)}
            assert (await labels(zm_a, item_id=rid))["total"] == 12                    # store A + store A2 only
            assert (await labels(zm_b, item_id=rid))["total"] == 4
            assert (await labels(zm_none))["total"] == 0
            assert (await labels(zm_a, series_region_code="ARU"))["labels"] == []       # zone B codes are invisible to zone A
            assert (await labels(foreign_admin))["total"] == 2
            await labels(site_manager, 403)
            await labels(expected=400, serial_from=5, serial_to=2)
            await labels(expected=400, series_region_code="D1")
            await labels(expected=422, serial_from=0)

            # ── replacement chain, written-off labels ─────────────────────────
            wid = (await call("GET", f"/asset-units/by-code/{D(10)}", 200))["id"]
            reason = {"reason": "Broken beyond repair, written off"}
            await call("POST", f"/asset-units/{wid}/write-off", 200, json=reason)
            g2 = await call("POST", f"/asset-units/{wid}/replace", 201, json={"size": "M"})
            assert g2["generation"] == 2 and [l["generation"] for l in g2["replaces_chain"]] == [1] and g2["replaced_by"] is None
            assert g2["replaces_chain"][0]["id"] == wid and g2["replaces_chain"][0]["status"] == "written_off"
            await call("POST", f"/asset-units/{g2['id']}/write-off", 200, json=reason)
            g3 = await call("POST", f"/asset-units/{g2['id']}/replace", 201, json={"store_id": store_b["id"]})   # replacement lands in zone B
            assert [l["generation"] for l in g3["replaces_chain"]] == [1, 2] and g3["generation"] == 3
            latest = await call("GET", f"/asset-units/by-code/{D(10)}", 200)
            assert latest["id"] == g3["id"] and latest["store_name"] == "Store B"
            old = await call("GET", f"/asset-units/{wid}", 200)
            assert old["replaces_chain"] == [] and old["replaced_by"]["generation"] == 2
            mid_admin = await call("GET", f"/asset-units/{g2['id']}", 200)
            assert mid_admin["replaced_by"]["generation"] == 3
            mid_zm = await call("GET", f"/asset-units/{g2['id']}", 200, zm_a)               # gen 3 is in zone B: hidden from zone A
            assert mid_zm["replaced_by"] is None and [l["generation"] for l in mid_zm["replaces_chain"]] == [1]
            await call("GET", f"/asset-units/by-code/{D(10)}", 200, zm_b)                    # zone B can see the live gen 3...
            assert (await call("GET", f"/asset-units/by-code/{D(10)}", 200, zm_b))["generation"] == 3
            assert (await call("GET", f"/asset-units/by-code/{D(10)}", 200, zm_a))["generation"] == 2   # ...zone A still finds its written-off gen 2
            assert (await labels(item_id=rid, series_region_code="DSM", serial_from=10, serial_to=10))["labels"][0]["status"] == "in_store"   # written-off gens left out
            assert [l["status"] for l in (await labels(item_id=rid, status_filter="written_off"))["labels"]] == ["written_off", "written_off"]

            # ── label cap: more than 500 matches -> truncated, narrowable ─────
            def breg(qty):
                return {"item_id": baton["id"], "store_id": store_a2["id"], "quantity": qty}
            await call("POST", "/asset-units/register", 201, json=breg(500))
            await call("POST", "/asset-units/register", 201, json=breg(1))
            big = await labels(item_id=baton["id"])
            assert (big["total"], len(big["labels"]), big["limit"], big["truncated"]) == (501, 500, 500, True)
            assert big["labels"][0]["unit_code"] == "BAT-MWZ-0001" and big["labels"][-1]["unit_code"] == "BAT-MWZ-0500"
            narrowed = await labels(item_id=baton["id"], serial_from=1, serial_to=500)
            assert (narrowed["total"], len(narrowed["labels"]), narrowed["truncated"]) == (500, 500, False)
            assert (await labels(item_id=baton["id"], serial_from=501))["labels"][0]["unit_code"] == "BAT-MWZ-0501"
            assert (await labels(zm_b, item_id=baton["id"]))["total"] == 0
    finally:
        async with AsyncSessionLocal() as db:
            for o in orgs:
                p = {"o": o}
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
