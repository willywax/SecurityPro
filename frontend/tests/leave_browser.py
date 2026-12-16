"""Leave UI checks with synthetic API fixtures; never contacts a backend.

Start Vite on 127.0.0.1:5179, then run python tests/leave_browser.py.
Requires the local Playwright Python package and Edge (or Playwright Chromium).
Screenshots and a JSON report are saved under frontend/test-results/leave/.
"""
import asyncio
import copy
import json
import os
from pathlib import Path
import re
from urllib.parse import urlparse, parse_qs
from uuid import uuid5, NAMESPACE_DNS
from playwright.async_api import async_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "test-results" / "leave"
BASE = os.environ.get("LEAVE_UI_URL", "http://127.0.0.1:5179")


def uid(name):
    return str(uuid5(NAMESPACE_DNS, "securitypro-leave-ui-" + name))


def fixtures(role):
    zones = [{"id": uid("coast"), "zone_name": "Coastal zone"}, {"id": uid("north"), "zone_name": "Northern zone"}]
    regions = [{"id": uid("dar"), "zone_id": uid("coast"), "region_name": "Dar es Salaam"}, {"id": uid("arusha"), "zone_id": uid("north"), "region_name": "Arusha"}]
    sites = [{"id": uid("mall"), "site_name": "Mlimani City", "region_id": uid("dar"), "status": "active"}, {"id": uid("bank"), "site_name": "NMB House", "region_id": uid("dar"), "status": "active"}, {"id": uid("lodge"), "site_name": "Arusha Lodge", "region_id": uid("arusha"), "status": "active"}]
    types = [{"id": uid(name), "name": name, "active": active, "requires_document": name == "Sick", "days_allowed": None} for name, active in [("Annual", True), ("Sick", True), ("Paternity", True), ("Emergency", True), ("Maternity", False)]]
    names = [("Asha", "Mussa"), ("Juma", "Kassim"), ("Neema", "Joseph"), ("Hassan", "Ali"), ("Grace", "Mrema"), ("Peter", "John"), ("Rehema", "Said"), ("Daniel", "Mollel"), ("Fatuma", "Salum"), ("Joseph", "Mushi")]
    employees = []
    for i, (first, last) in enumerate(names):
        site = sites[2 if i == 7 else i % 2]
        employees.append(dict(id=uid(first), employee_id=f"EMP{i+1:04}", guard_no=f"G{i+1:04}", first_name=first, last_name=last, employee_type="guard", employment_status="active", org_id=uid("org"), region_id=site["region_id"], current_site_id=site["id"] if i < 8 else None, current_site_name=site["site_name"] if i < 8 else None, photo_url=None))
    dates = [("2026-12-20", "2026-12-24", 5, "pending", "Annual"), ("2026-12-16", "2027-01-12", 28, "approved", "Annual"), ("2026-12-14", "2026-12-20", 7, "approved", "Sick"), ("2026-12-18", "2026-12-20", 3, "approved", "Paternity"), ("2026-12-05", "2026-12-12", 8, "approved", "Annual"), ("2026-12-22", "2026-12-26", 5, "pending", "Emergency"), ("2026-12-01", "2026-12-04", 4, "completed", "Annual"), ("2026-12-23", "2026-12-26", 4, "rejected", "Annual")]
    requests = []
    for i, (start, end, days, status, kind) in enumerate(dates):
        requests.append(dict(id=uid(f"request-{i}"), org_id=uid("org"), employee_id=employees[i]["id"], leave_type_id=uid(kind), start_date=start, end_date=end, days=days, status=status,
            reason="Visiting family over the holiday period. Cover is being arranged with the site team.", document_url="employees/documents/medical.pdf" if kind == "Sick" else None,
            requested_by=uid("zm"), created_at="2026-12-14T08:30:00Z", decided_by=uid("hr") if status != "pending" else None,
            decided_at="2026-12-15T06:45:00Z" if status != "pending" else None, decision_note="Approved. Please hand over before leaving." if status == "approved" else None,
            actual_return_date="2026-12-05" if status == "completed" else None, on_leave=i in (1, 2), overdue_return=i == 4, warnings=[]))
    covers = {row["id"]: [] for row in requests}
    covers[requests[1]["id"]] = [{"id": uid("cover-1"), "leave_request_id": requests[1]["id"], "reliever_employee_id": employees[8]["id"], "site_id": employees[1]["current_site_id"], "start_date": requests[1]["start_date"], "end_date": requests[1]["end_date"]}]
    if role == "zone_manager":
        employees = [row for row in employees if row["region_id"] == uid("dar")]
        requests = [row for row in requests if row["employee_id"] in {emp["id"] for emp in employees}]
        sites = sites[:2]
    return dict(zones=zones, regions=regions, sites=sites, types=types, employees=employees, requests=requests, covers=covers,
        user=dict(id=uid("hr" if role == "hr" else "zm"), org_id=uid("org"), first_name="Mary" if role == "hr" else "David", last_name="Kimaro", role=role, employee_id=None),
        posts=[], fail_list=False, fail_cover=False, fail_create=False, unknown=[])


async def route_api(route, state):
    request = route.request
    path = urlparse(request.url).path.split("/api", 1)[-1]
    params = parse_qs(urlparse(request.url).query)
    method = request.method
    status, data = 200, None
    if method == "OPTIONS":
        await route.fulfill(status=204, headers={"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "*", "Access-Control-Allow-Methods": "*"})
        return
    if method == "GET":
        if path == "/auth/me": data = state["user"]
        elif path == "/organization": data = {"id": uid("org"), "name": "Lakezone Security", "accent_color": "#0F172A"}
        elif path == "/notifications": data = []
        elif path == "/employees/counts": data = {"total_active": len(state["employees"])}
        elif path == "/leave-types": data = state["types"]
        elif path == "/zones": data = state["zones"]
        elif path == "/regions": data = state["regions"]
        elif path == "/sites": data = {"sites": state["sites"], "total": len(state["sites"]), "page": 1, "page_size": 100, "total_pages": 1}
        elif path == "/employees": data = {"employees": state["employees"], "total": len(state["employees"]), "page": 1, "page_size": 500, "total_pages": 1}
        elif path == "/leave-requests":
            if state["fail_list"]: status, data = 503, {"detail": "Test connection interrupted"}
            else:
                # Two pages prove that cards/search/calendar consume the complete response.
                page = int(params.get("page", ["1"])[0])
                data = {"leave_requests": state["requests"][(page-1)*4:page*4], "total": len(state["requests"]), "page": page, "page_size": 4, "total_pages": (len(state["requests"])+3)//4}
        elif path.startswith("/leave-requests/"):
            parts = path.split("/")
            if len(parts) == 4 and parts[-1] == "relievers": data = state["covers"].get(parts[2], [])
            else: data = next((row for row in state["requests"] if row["id"] == parts[2]), None)
        elif path.endswith("/active-contract"): data = {"id": uid("contract"), "end_date": "2027-06-30", "start_date": "2026-06-30", "status": "active"}
        elif path.endswith("/documents"): data = []
        elif path == "/files/signed-url": data = {"url": "https://example.invalid/test-document", "expires_in": 3600}
        elif path == "/allocations/available-guards": data = [row for row in state["employees"] if row["current_site_id"] is None]
        elif path.startswith("/employees/"): data = next((row for row in state["employees"] if row["id"] == path.split("/")[2]), None)
    elif method == "POST":
        body = request.post_data_json
        state["posts"].append((path, body))
        if path == "/leave-requests":
            if state["fail_create"]:
                status, data = 422, {"detail": [{"loc": ["body", "reason"], "msg": "Please give more detail."}]}
            else:
                data = {**copy.deepcopy(state["requests"][0]), **body, "id": uid("new-request"), "status": "pending", "days": 28, "requested_by": state["user"]["id"]}
                state["requests"].insert(0, data)
                state["covers"][data["id"]] = []
                status = 201
        elif path.endswith("/relievers"):
            if state["fail_cover"]: status, data = 400, {"detail": "Reliever is allocated during these dates"}
            else:
                request_id = path.split("/")[2]
                data = {"id": uid("new-cover"), "leave_request_id": request_id, **body}
                state["covers"].setdefault(request_id, []).append(data)
                status = 201
        else:
            parts = path.split("/")
            row = next((row for row in state["requests"] if row["id"] == parts[2]), None)
            if row and parts[-1] in {"approve", "reject", "return"}:
                row["status"] = {"approve": "approved", "reject": "rejected", "return": "completed"}[parts[-1]]
                row.update(body)
                data = row
    if data is None:
        state["unknown"].append(f"{method} {path}")
        status, data = 501, {"detail": "Unmocked test endpoint"}
    await route.fulfill(status=status, content_type="application/json", body=json.dumps(data), headers={"Access-Control-Allow-Origin": "*"})


async def assert_no_overflow(page):
    assert await page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"), "Page has horizontal overflow"


async def check(browser, role, width):
    state = fixtures(role)
    context = await browser.new_context(viewport={"width": width, "height": 1000 if width > 375 else 844}, reduced_motion="reduce")
    await context.route("**/api/**", lambda route: route_api(route, state))
    await context.add_init_script("""localStorage.setItem('access_token', 'leave-fixture-token');
      const NativeDate = Date; window.Date = class extends NativeDate { constructor(...args) { super(...(args.length ? args : ['2026-12-16T09:00:00Z'])); } static now() { return new NativeDate('2026-12-16T09:00:00Z').getTime(); } };
    """)
    page = await context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    prefix = f"{role}-{width}"
    try:
        await page.goto(BASE + "/leave", wait_until="networkidle", timeout=90000)
        await expect(page.get_by_role("heading", name="Leave", exact=True)).to_be_visible()
        await expect(page.get_by_role("button", name="Request leave", exact=True)).to_be_enabled()
        await expect(page.get_by_role("button", name=re.compile("Open leave for Asha"))).to_be_visible()
        await assert_no_overflow(page)
        await page.screenshot(path=OUTPUT / f"{prefix}-requests.png", full_page=True, animations="disabled")

        await page.get_by_role("button", name=re.compile("Pending")).first.click()
        await expect(page).to_have_url(re.compile("summary=pending"))
        await expect(page.get_by_role("button", name=re.compile("Open leave for"))).to_have_count(2)
        await page.get_by_role("button", name="Clear filters", exact=True).click()
        await page.get_by_label("Search guard", exact=True).fill("G0007")
        await expect(page.get_by_role("button", name=re.compile("Open leave for Rehema"))).to_be_visible()
        await expect(page.get_by_role("button", name=re.compile("Open leave for"))).to_have_count(1)
        await page.reload(wait_until="networkidle")
        await expect(page.get_by_label("Search guard", exact=True)).to_have_value("G0007")
        await page.get_by_role("button", name="Clear filters", exact=True).click()

        await page.get_by_role("tab", name="Calendar").click()
        await expect(page.get_by_role("heading", name="December 2026")).to_be_visible()
        await assert_no_overflow(page)
        await page.get_by_role("region", name="Leave calendar").screenshot(path=OUTPUT / f"{prefix}-calendar.png", animations="disabled")
        await page.get_by_role("button", name="Next month").click()
        await expect(page.get_by_role("heading", name="January 2027")).to_be_visible()
        await expect(page.get_by_text("Juma Kassim", exact=True).filter(visible=True)).to_be_visible()
        await page.get_by_role("tab", name="Requests").click()
        await page.get_by_role("button", name=re.compile("Open leave for Asha")).click()
        dialog = page.get_by_role("dialog")
        await expect(dialog).to_be_visible()
        if role == "hr":
            await expect(dialog.get_by_role("button", name="Approve", exact=True)).to_be_visible()
            await dialog.get_by_role("button", name="Reject", exact=True).click()
            await dialog.get_by_role("button", name="Reject leave", exact=True).click()
            await expect(dialog.get_by_text("Add a note explaining this decision.")).to_be_visible()
            await dialog.get_by_role("button", name="Cancel", exact=True).click()
        else:
            assert await dialog.get_by_role("button", name="Approve", exact=True).count() == 0
            assert await dialog.get_by_role("button", name="Reject", exact=True).count() == 0
            await expect(dialog.get_by_role("button", name="Assign reliever", exact=True)).to_be_visible()
        await assert_no_overflow(page)
        await page.screenshot(path=OUTPUT / f"{prefix}-details.png", full_page=False, animations="disabled")
        if width == 375:
            bounds = await dialog.bounding_box()
            assert abs(bounds["x"]) < 1 and abs(bounds["width"] - width) < 1
            assert abs(bounds["height"] - 844) < 1

        # Tab stays inside the drawer and Escape closes it.
        await page.keyboard.press("Tab")
        assert await page.evaluate("!!document.activeElement.closest('[role=dialog]')")
        await page.keyboard.press("Escape")
        await expect(dialog).not_to_be_visible()

        await page.get_by_role("button", name="Request leave", exact=True).click()
        dialog = page.get_by_role("dialog")
        await dialog.get_by_role("combobox", name="Guard", exact=False).click()
        await page.get_by_role("option", name=re.compile("Asha Mussa")).click()
        await dialog.get_by_role("combobox", name="Leave type").click()
        await page.get_by_role("option", name="Annual", exact=True).click()
        await dialog.get_by_label("First day of leave").fill("2026-12-16")
        await dialog.get_by_label("Last day of leave").fill("2027-01-12")
        await dialog.get_by_label("Reason", exact=False).fill("Family visit in January.")
        await expect(dialog.get_by_text("28 days · returns to work 13 Jan 2027")).to_be_visible()
        await expect(dialog.get_by_text("30 Jun 2027", exact=True)).to_be_visible()
        await assert_no_overflow(page)
        await dialog.locator(".overflow-y-auto").evaluate("el => el.scrollTop = 0")
        await page.screenshot(path=OUTPUT / f"{prefix}-request-form.png", full_page=False, animations="disabled")

        if role == "hr" and width == 1440:
            state["fail_create"] = True
            await dialog.get_by_role("button", name="Request leave", exact=True).click()
            await expect(dialog.get_by_text("Please give more detail.")).to_be_visible()
            await expect(dialog.get_by_label("Reason", exact=False)).to_have_value("Family visit in January.")
            state["fail_create"] = False
            await dialog.get_by_role("combobox", name="Reliever", exact=True).click()
            await page.get_by_role("option", name=re.compile("Fatuma Salum")).click()
            state["fail_cover"] = True
            await dialog.get_by_role("button", name="Request leave", exact=True).click()
            await expect(dialog.get_by_text("Request saved · cover needs attention")).to_be_visible()
            state["fail_cover"] = False
            await dialog.get_by_role("button", name="Retry assignment", exact=True).click()
            await expect(page.get_by_role("heading", name="Leave details", exact=True)).to_be_visible()
            assert len([path for path, body in state["posts"] if path == "/leave-requests"]) == 2  # First attempt was a validation error.
            assert len([path for path, body in state["posts"] if path.endswith("/relievers")]) == 2
            # Own request must not offer Approve or Reject even for HR.
            assert await page.get_by_role("dialog").get_by_role("button", name="Approve", exact=True).count() == 0
            assert await page.get_by_role("dialog").get_by_role("button", name="Reject", exact=True).count() == 0
        await page.keyboard.press("Escape")
        await expect(page.get_by_role("dialog")).not_to_be_visible()
        if role == "hr" and width == 1440:
            # Exercise successful decisions and return, not only permission visibility.
            await page.get_by_role("button", name=re.compile("Open leave for Peter")).click()
            dialog = page.get_by_role("dialog")
            await dialog.get_by_role("button", name="Approve", exact=True).click()
            await dialog.get_by_role("button", name="Approve leave", exact=True).click()
            await expect(dialog.get_by_text("Approved", exact=True)).to_be_visible()
            await page.keyboard.press("Escape")
            await page.get_by_role("button", name=re.compile("Open leave for Juma")).click()
            dialog = page.get_by_role("dialog")
            await dialog.get_by_role("button", name="Confirm return", exact=True).click()
            await dialog.get_by_label("First day back at work").fill("2026-12-16")
            await dialog.get_by_role("button", name="Confirm return", exact=True).click()
            await expect(dialog.get_by_text("Completed", exact=True)).to_be_visible()
            await page.keyboard.press("Escape")
            await page.get_by_label("Search guard", exact=True).fill("No matching guard")
            await expect(page.get_by_role("heading", name="No requests match these filters")).to_be_visible()
            await page.get_by_role("button", name="Clear filters", exact=True).first.click()
            state["fail_list"] = True
            await page.get_by_role("button", name="Refresh leave", exact=True).click()
            await expect(page.get_by_role("button", name="Retry", exact=True)).to_be_visible(timeout=15000)
            state["fail_list"] = False
            await page.get_by_role("button", name="Retry", exact=True).click()
            await expect(page.get_by_role("button", name=re.compile("Open leave for Peter"))).to_be_visible()
        if width == 375:
            await page.get_by_test_id("btn-mobile-menu").click()
            await expect(page.get_by_test_id("nav-leave").last).to_be_visible()
            await page.get_by_test_id("nav-leave").last.click()

        assert not errors, errors
        assert not state["unknown"], state["unknown"]
        print(f"PASS {prefix}: list, cards, persisted filters, calendar, drawer permissions, keyboard, request form, overflow", flush=True)
        return {"role": role, "width": width, "passed": True, "page_errors": errors}
    except Exception:
        await page.screenshot(path=OUTPUT / f"{prefix}-failure.png", full_page=False, animations="disabled")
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
            # Independent fixtures permit two contexts at a time without overloading CI.
            limit = asyncio.Semaphore(2)
            async def bounded_check(role, width):
                async with limit:
                    return await check(browser, role, width)
            report = await asyncio.gather(*(bounded_check(role, width)
                for role in ("zone_manager", "hr") for width in (375, 768, 1440)))
            (OUTPUT / "report.json").write_text(json.dumps({"mode": "synthetic API fixtures; no live backend", "checks": report}, indent=2))
        finally:
            await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
