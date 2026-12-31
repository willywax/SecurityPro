"""Guard leave UI part 2: leave state on employee, site, picker, daily-log and offboarding screens.

Synthetic API fixtures only; never contacts a backend. Start Vite on 127.0.0.1:5179, then run
python tests/leave_part2_browser.py. Each page is checked for four guards: no leave, on leave with a
reliever, on leave without a reliever, and an overdue return. Roles: hr and zone_manager.
Screenshots and report: frontend/test-results/leave-part2/ (ignored).
"""
import asyncio
import json
import os
import re
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from uuid import NAMESPACE_DNS, uuid5

from playwright.async_api import async_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "test-results" / "leave-part2"
BASE = os.environ.get("LEAVE_UI_URL", "http://127.0.0.1:5179")
TODAY = "2026-12-16"


def uid(name):
    return str(uuid5(NAMESPACE_DNS, "securitypro-leave-part2-" + name))


SITE = uid("site-mall")
REGION, ZONE = uid("dar"), uid("coast")


def guard(key, first, last, n, site=True, on_leave=False, overdue=False):
    return dict(id=uid(key), employee_id=f"EMP{n:04}", guard_no=f"G{n:04}", first_name=first, middle_name=None, last_name=last,
                employee_type="guard", employment_status="active", org_id=uid("org"), region_id=REGION, region_name="Dar es Salaam",
                zone_name="Coastal zone", current_site_id=SITE if site else None, current_site_name="Mlimani City" if site else None,
                availability_status="allocated" if site else "available", photo_url=None, phone_1=f"+2557000000{n:02}",
                on_leave=on_leave, overdue_return=overdue, display_status="on_leave" if on_leave else "active",
                physical_address="Dar es Salaam", kit_score=None, completion_percent=80, total_employment_periods=1)


def fixtures(role):
    g = {
        "none": guard("none", "Asha", "Mussa", 1),
        "covered": guard("covered", "Juma", "Kassim", 2, on_leave=True),
        "uncovered": guard("uncovered", "Neema", "Joseph", 3, on_leave=True),
        "overdue": guard("overdue", "Hassan", "Ali", 4, overdue=True),
        "reliever": guard("reliever", "Peter", "John", 5, site=False),
        "away": guard("away", "Rehema", "Said", 6, site=False, on_leave=True),     # unallocated, on leave: picker
        "booked": guard("booked", "Daniel", "Mollel", 7, site=False),               # unallocated, future leave: picker
        "free": guard("free", "Fatuma", "Salum", 8, site=False),
    }

    def req(key, employee, start, end, status="approved"):
        return dict(id=uid("req-" + key), org_id=uid("org"), employee_id=g[employee]["id"], leave_type_id=uid("annual"),
                    start_date=start, end_date=end, days=5, status=status, reason="Family visit", document_url=None,
                    requested_by=uid("zm"), decided_by=uid("hr"), decided_at="2026-12-01T06:00:00Z", decision_note=None,
                    actual_return_date=None, created_at="2026-12-01T05:00:00Z", on_leave=start <= TODAY <= end and status == "approved",
                    overdue_return=status == "approved" and end < TODAY, warnings=[])
    requests = [
        req("covered", "covered", "2026-12-10", "2027-01-12"),
        req("uncovered", "uncovered", "2026-12-14", "2026-12-20"),
        req("overdue", "overdue", "2026-12-05", "2026-12-12"),
        req("away", "away", "2026-12-15", "2026-12-22"),
        req("booked", "booked", "2026-12-28", "2026-12-30"),
        req("none-past", "none", "2026-11-01", "2026-11-03", status="completed") | {"actual_return_date": "2026-11-04"},
        req("covered-future", "covered", "2027-03-01", "2027-03-05", status="pending"),
    ]
    covers = {r["id"]: [] for r in requests}
    covers[uid("req-covered")] = [dict(id=uid("cover"), leave_request_id=uid("req-covered"), reliever_employee_id=g["reliever"]["id"],
                                       site_id=SITE, start_date="2026-12-10", end_date="2027-01-12")]
    allocations = [dict(id=uid("alloc-" + k), employee_id=g[k]["id"], employee_name=f"{g[k]['first_name']} {g[k]['last_name']}",
                        guard_no=g[k]["guard_no"], phone=g[k]["phone_1"], photo_url=None, site_id=SITE, site_name="Mlimani City",
                        start_date="2026-06-01", end_date=None, status="active", notes=None, created_at="2026-06-01T00:00:00Z")
                   for k in ("none", "covered", "uncovered", "overdue")]
    # Server roster for today: guards on leave removed, the reliever added; the overdue guard's leave has ended.
    roster = [g[k] for k in ("none", "overdue", "reliever")]
    return dict(g=g, requests=requests, covers=covers, allocations=allocations, roster=roster, posts=[], unknown=[], employee_params=[],
                user=dict(id=uid(role), org_id=uid("org"), first_name="Mary", last_name="Kimaro", role=role, employee_id=None, email=f"{role}@test.local"))


def employees_page(rows):
    return {"employees": rows, "total": len(rows), "page": 1, "page_size": 50, "total_pages": 1,
            "counts": {"total_active": len(rows), "total_guards": len(rows), "total_staff": 0, "unallocated_guards": 4}}


async def route_api(route, state):
    request = route.request
    url = urlparse(request.url)
    path, params, method = url.path.split("/api", 1)[-1], parse_qs(url.query), request.method
    one = lambda key: params.get(key, [None])[0]
    g = state["g"]
    status, data = 200, None
    if method == "OPTIONS":
        await route.fulfill(status=204, headers={"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "*", "Access-Control-Allow-Methods": "*"})
        return
    if method == "GET":
        if path == "/auth/me": data = state["user"]
        elif path == "/organization": data = {"id": uid("org"), "name": "Lakezone Security", "accent_color": "#0F172A"}
        elif path in ("/notifications", "/zones/my-zones"): data = []
        elif path == "/zones": data = [{"id": ZONE, "zone_name": "Coastal zone"}]
        elif path == "/regions": data = [{"id": REGION, "zone_id": ZONE, "region_name": "Dar es Salaam"}]
        elif path == "/leave-types": data = [{"id": uid("annual"), "name": "Annual", "active": True, "requires_document": False}]
        elif path == "/sites": data = {"sites": [{"id": SITE, "site_name": "Mlimani City", "region_id": REGION, "status": "active"}], "total": 1, "page": 1, "page_size": 100, "total_pages": 1}
        elif path == "/sites/options": data = [{"id": SITE, "site_name": "Mlimani City", "region_id": REGION}]
        elif path == f"/sites/{SITE}": data = {"id": SITE, "site_id": "S1", "site_name": "Mlimani City", "region_id": REGION, "region_name": "Dar es Salaam", "zone_name": "Coastal zone", "status": "active", "client_id": uid("client"), "client_name": "Mlimani Holdings", "guards_required": 6}
        elif path == "/employees":
            state["employee_params"].append(params)
            rows = list(g.values())
            if one("on_leave") == "true": rows = [r for r in rows if r["on_leave"] or r["overdue_return"]]
            if one("availability_status"): rows = [r for r in rows if r["availability_status"] == one("availability_status")]
            data = employees_page(rows)
        elif path == "/employees/counts": data = {"total_active": len(g)}
        elif path == "/reports/contract-expiry": data = {"within_30_days": 0, "contracts": []}
        elif path == "/leave-requests":
            rows = state["requests"]
            if one("status"): rows = [r for r in rows if r["status"] == one("status")]
            if one("employee_id"): rows = [r for r in rows if r["employee_id"] == one("employee_id")]
            data = {"leave_requests": rows, "total": len(rows), "page": 1, "page_size": 100, "total_pages": 1}
        elif path.startswith("/leave-requests/"):
            parts = path.split("/")
            data = state["covers"].get(parts[2], []) if parts[-1] == "relievers" else next((r for r in state["requests"] if r["id"] == parts[2]), None)
        elif path == f"/allocations/sites/{SITE}/guards": data = state["allocations"]
        elif path == f"/allocations/sites/{SITE}/duty-roster": data = state["roster"]
        elif path == "/allocations/available-guards": data = [g[k] for k in ("booked", "free", "reliever")]
        elif path == "/daily-logs/check": data = None; status = 200
        elif path.startswith("/daily-logs") or path.startswith("/sites/"): data = []
        elif path.startswith("/employees/"):
            parts = path.split("/")
            employee = next((r for r in g.values() if r["id"] == parts[2]), None)
            if len(parts) == 3: data = employee
            elif parts[3] == "completion": data = {"overall_percent": 80, "sections": {}}
            elif parts[3] == "active-contract": data = {"id": uid("contract"), "end_date": "2027-06-30", "status": "active"}
            elif parts[3] in ("assets", "kit") and len(parts) > 4: data = {}
            else: data = []
        elif path.startswith("/allocations/employees/") or path.startswith("/files"): data = []
        if path == "/daily-logs/check":
            body = json.dumps(state.get("existing") if one("log_date") == TODAY else None)
            await route.fulfill(status=200, content_type="application/json", body=body, headers={"Access-Control-Allow-Origin": "*"})
            return
    elif method == "POST":
        body = request.post_data_json
        state["posts"].append((path, body))
        if path == "/daily-logs":
            data = {"id": uid("log"), "site_id": SITE, "site_name": "Mlimani City", "log_date": TODAY, "log_status": "morning_only", "morning_submitted": True,
                    "evening_submitted": False, "attendance": [], "incidents": [], "overall_status": "normal", "notes": None}
            status = 201
    if data is None:
        state["unknown"].append(f"{method} {path}")
        status, data = 501, {"detail": "Unmocked test endpoint"}
    await route.fulfill(status=status, content_type="application/json", body=json.dumps(data), headers={"Access-Control-Allow-Origin": "*"})


async def check(browser, role):
    state = fixtures(role)
    g = state["g"]
    context = await browser.new_context(viewport={"width": 1440, "height": 1000}, reduced_motion="reduce")
    await context.route("**/api/**", lambda route: route_api(route, state))
    await context.add_init_script("""localStorage.setItem('access_token', 'leave-fixture-token');
      const NativeDate = Date; window.Date = class extends NativeDate { constructor(...args) { super(...(args.length ? args : ['2026-12-16T09:00:00Z'])); } static now() { return new NativeDate('2026-12-16T09:00:00Z').getTime(); } };
    """)
    page = await context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    prefix = role
    hr = role == "hr"
    try:
        # 1. Employee list: badge per scenario and the On leave filter sends on_leave=true.
        await page.goto(BASE + "/employees", wait_until="networkidle", timeout=90000)
        table = page.locator("table")
        row = lambda name: table.locator("tr", has_text=name)
        await expect(row("Asha Mussa").get_by_test_id("leave-state-badge")).to_have_count(0)
        await expect(row("Juma Kassim").get_by_test_id("leave-state-badge")).to_have_text("On leave")
        await expect(row("Neema Joseph").get_by_test_id("leave-state-badge")).to_have_text("On leave")
        await expect(row("Hassan Ali").get_by_test_id("leave-state-badge")).to_have_text("Overdue return")
        await page.get_by_test_id("select-status-filter").click()
        await page.get_by_role("option", name="On leave").click()
        await expect(row("Asha Mussa")).to_have_count(0)
        await expect(row("Hassan Ali")).to_have_count(1)
        assert any(p.get("on_leave") == ["true"] and "status_filter" not in p for p in state["employee_params"]), state["employee_params"]
        await page.screenshot(path=OUTPUT / f"{prefix}-employee-list.png")

        # 2. Employee page banner per scenario, Confirm return only for approvers, Leave tab with prefilled request.
        await page.goto(BASE + f"/employees/{g['none']['id']}", wait_until="networkidle")
        await expect(page.get_by_role("heading", name="Asha Mussa")).to_be_visible()
        await expect(page.get_by_test_id("employee-leave-banner")).to_have_count(0)

        await page.goto(BASE + f"/employees/{g['covered']['id']}", wait_until="networkidle")
        banner = page.get_by_test_id("employee-leave-banner")
        await expect(banner).to_contain_text("On leave until 12 Jan")
        await expect(banner).to_contain_text("Reliever:")
        await expect(banner).to_contain_text("Peter John")
        await expect(banner.get_by_role("button", name="Confirm return")).to_have_count(1 if hr else 0)
        assert "bg-amber-50" in await banner.get_attribute("class")
        await page.screenshot(path=OUTPUT / f"{prefix}-employee-covered.png")
        if hr:
            await banner.get_by_role("button", name="Confirm return").click()
            await expect(page.get_by_label("First day back at work")).to_be_visible()
            await page.keyboard.press("Escape")
        await page.get_by_role("tab", name="Leave").click()
        tab = page.get_by_test_id("employee-leave-tab")
        await expect(tab.get_by_role("listitem")).to_have_count(2)
        await expect(tab).to_contain_text("1 Mar – 5 Mar")
        await tab.get_by_role("button", name="Request leave").click()
        await expect(page.get_by_role("dialog").get_by_role("combobox").first).to_contain_text("Juma Kassim")
        await page.screenshot(path=OUTPUT / f"{prefix}-employee-request-prefilled.png")
        await page.keyboard.press("Escape")

        await page.goto(BASE + f"/employees/{g['uncovered']['id']}", wait_until="networkidle")
        await expect(page.get_by_test_id("employee-leave-banner")).to_contain_text("On leave until 20 Dec")
        await expect(page.get_by_test_id("employee-leave-banner")).to_contain_text("No reliever")

        await page.goto(BASE + f"/employees/{g['overdue']['id']}", wait_until="networkidle")
        banner = page.get_by_test_id("employee-leave-banner")
        await expect(banner).to_contain_text("Return overdue · leave ended 12 Dec")
        assert "bg-red-50" in await banner.get_attribute("class")
        await page.screenshot(path=OUTPUT / f"{prefix}-employee-overdue.png")

        # 3. Offboarding warns about leave starting after the last working day (hr/admin/director only see Offboard).
        if hr:
            await page.goto(BASE + f"/employees/{g['covered']['id']}", wait_until="networkidle")
            await page.get_by_role("button", name="Offboard").click()
            await page.locator("input[type=date]").first.fill("2026-12-20")
            warning = page.get_by_test_id("offboard-leave-warning")
            await expect(warning).to_contain_text("1 future leave request will be cancelled")
            await expect(warning).to_contain_text("1 Mar – 5 Mar")
            await page.screenshot(path=OUTPUT / f"{prefix}-offboard-warning.png")
            await page.goto(BASE + f"/employees/{g['none']['id']}", wait_until="networkidle")
            await page.get_by_role("button", name="Offboard").click()
            await page.locator("input[type=date]").first.fill("2026-12-20")
            await expect(page.get_by_test_id("offboard-leave-warning")).to_have_count(0)

        # 4. Site guards tab: muted rows, reliever with dates, amber Uncovered + Assign reliever, transfer left to the server.
        await page.goto(BASE + f"/sites/{SITE}", wait_until="networkidle")
        await page.get_by_role("tab", name=re.compile("Guards")).click()
        site_row = lambda name: page.locator("tbody tr", has_text=name)
        await expect(site_row("Asha Mussa").get_by_test_id("site-guard-leave")).to_have_count(0)
        await expect(site_row("Juma Kassim")).to_have_attribute("data-on-leave", "true")
        await expect(site_row("Juma Kassim")).to_contain_text("Reliever: Peter John · 10 Dec – 12 Jan")
        await expect(site_row("Neema Joseph")).to_contain_text("Uncovered")
        await expect(site_row("Neema Joseph").get_by_role("button", name="Assign reliever")).to_be_visible()
        await expect(site_row("Hassan Ali")).to_contain_text("Return overdue · leave ended 12 Dec")
        # The server decides (it refuses only when cover is booked at this site), so Transfer stays available.
        for name in ("Asha Mussa", "Juma Kassim", "Neema Joseph", "Hassan Ali"):
            await expect(site_row(name).get_by_role("button", name="Transfer")).to_be_enabled()
        await page.screenshot(path=OUTPUT / f"{prefix}-site-guards.png")
        await site_row("Neema Joseph").get_by_role("button", name="Assign reliever").click()
        await expect(page.get_by_role("dialog")).to_contain_text("Assign reliever")
        await page.keyboard.press("Escape")

        # 5. Allocation picker: guards on leave are listed but disabled; later leave is only a note.
        await page.get_by_role("button", name="Assign Guard").click()
        rows = page.get_by_test_id("picker-on-leave")
        await expect(rows.filter(has_text="Rehema Said")).to_contain_text("On leave until 22 Dec")
        await expect(page.get_by_role("button", name=re.compile("Daniel Mollel"))).to_contain_text("Leave booked from 28 Dec")
        await expect(page.get_by_role("button", name=re.compile("Fatuma Salum"))).to_be_enabled()
        await expect(page.get_by_role("button", name=re.compile("Rehema Said"))).to_have_count(0)
        await page.screenshot(path=OUTPUT / f"{prefix}-assign-picker.png")

        # 6. Daily log: roster rows (with reliever) are submittable; guards on leave are locked and not submitted.
        await page.goto(BASE + f"/daily-logs/new?site_id={SITE}&date={TODAY}", wait_until="networkidle")
        locked = page.get_by_test_id("daily-log-on-leave")
        await expect(locked).to_have_count(2)
        await expect(locked.filter(has_text="Juma Kassim")).to_contain_text("On leave until 12 Jan")
        await expect(locked.filter(has_text="Neema Joseph")).to_contain_text("On leave until 20 Dec")
        await expect(page.locator("tbody tr", has_text="Peter John")).to_contain_text("Reliever")
        await expect(page.get_by_text("2 on leave (not counted)")).to_be_visible()
        await page.screenshot(path=OUTPUT / f"{prefix}-daily-log.png")
        await page.get_by_role("button", name=re.compile("Save morning Shift")).click()
        for _ in range(50):
            if any(p[0] == "/daily-logs" for p in state["posts"]): break
            await page.wait_for_timeout(100)
        body = next(b for p, b in state["posts"] if p == "/daily-logs")
        submitted = {a["employee_id"] for a in body["attendance"]}
        assert submitted == {g["none"]["id"], g["overdue"]["id"], g["reliever"]["id"]}, submitted

        # 7. Existing log (morning saved before Juma's leave was approved): Juma's row is dropped and locked,
        #    the reliever is added for the evening, and only roster guards are sent.
        row = lambda k: dict(id=uid("att-" + k), employee_id=g[k]["id"], employee_name=f"{g[k]['first_name']} {g[k]['last_name']}", guard_no=g[k]["guard_no"],
                             shift_assignment="both", morning_status="present", evening_status="present", morning_notes=None, evening_notes=None)
        state["existing"] = {"id": uid("log"), "site_id": SITE, "site_name": "Mlimani City", "zone_name": "Coastal zone", "log_date": TODAY, "log_status": "morning_only",
                             "morning_submitted": True, "evening_submitted": False, "overall_status": "normal", "notes": None, "incidents": [],
                             "attendance": [row("none"), row("covered"), row("overdue")]}
        state["posts"].clear()
        await page.goto(BASE + f"/daily-logs/new?site_id={SITE}&date=2026-12-15", wait_until="networkidle")
        await page.locator("input[type=date]").fill(TODAY)
        await expect(page.get_by_test_id("daily-log-on-leave").filter(has_text="Juma Kassim")).to_have_count(1)
        await expect(page.locator("tbody tr", has_text="Peter John")).to_contain_text("Reliever")
        await page.get_by_role("button", name=re.compile("Save evening Shift")).click()
        for _ in range(50):
            if any(p[0] == "/daily-logs" for p in state["posts"]): break
            await page.wait_for_timeout(100)
        body = next(b for p, b in state["posts"] if p == "/daily-logs")
        assert {a["employee_id"] for a in body["attendance"]} == {g["none"]["id"], g["overdue"]["id"], g["reliever"]["id"]}, body
        assert body["log_date"] == TODAY and body["shift_being_submitted"] == "evening", body

        assert not errors, errors
        assert not state["unknown"], state["unknown"]
        print(f"PASS {prefix}: employee list, employee page, offboarding, site guards, picker, daily log", flush=True)
        return {"role": role, "passed": True}
    except Exception:
        await page.screenshot(path=OUTPUT / f"{prefix}-failure.png")
        print(f"FAIL {prefix}; browser errors: {errors}; unknown calls: {state['unknown']}", flush=True)
        raise
    finally:
        await context.close()


async def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        edge = Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")
        browser = await p.chromium.launch(headless=True, **({"executable_path": str(edge)} if edge.exists() else {}))
        try:
            report = [await check(browser, role) for role in ("hr", "zone_manager")]
            (OUTPUT / "report.json").write_text(json.dumps({"mode": "synthetic API fixtures; no live backend", "checks": report}, indent=2))
        finally:
            await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
