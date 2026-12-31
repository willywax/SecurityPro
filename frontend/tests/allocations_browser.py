"""Guard allocation UI against a live LOCAL backend (disposable Docker DB): admin at 1440px, zone manager at 375px.

Start the backend on the Docker DB (port 8001, CORS_ORIGINS=http://127.0.0.1:5179) and Vite with VITE_API_URL=http://localhost:8001 on 127.0.0.1:5179, then run
python tests/allocations_browser.py. It creates its own zones, sites, guards and users (new names on every run).
Every request that is not to localhost is blocked. Screenshots: frontend/test-results/allocations/ (ignored).
"""
import asyncio
import json
import os
import re
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

from playwright.async_api import async_playwright, expect

OUTPUT = Path(__file__).resolve().parents[1] / "test-results" / "allocations"
BASE = "http://127.0.0.1:5179"
API = os.environ.get("ALLOC_API_URL", "http://127.0.0.1:8001")  # not localhost: IPv6 fallback adds 2 s per call
LOCAL = {"localhost", "127.0.0.1"}
assert urlparse(API).hostname in LOCAL, "local backend only"
TODAY = (datetime.now(timezone.utc) + timedelta(hours=3)).date()  # Tanzania


def day(offset):
    return str(TODAY + timedelta(days=offset))


def label(offset, year=False):
    d = TODAY + timedelta(days=offset)
    return f"{d.day} {d:%b}" + (f" {d.year}" if year else "")


def api(method, path, token=None, body=None, expected=(200, 201)):
    request = urllib.request.Request(API + "/api" + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
    try:
        with urllib.request.urlopen(request) as response:
            status, data = response.status, json.load(response)
    except urllib.error.HTTPError as error:
        status, data = error.code, error.read().decode()
    assert status in expected, (method, path, status, data)
    return data


def login(email, password):
    return api("POST", "/auth/login", body={"email": email, "password": password})["access_token"]


def seed():
    run = uuid4().hex[:5]
    admin = login("admin@securityops.com", "Admin123!")
    call = lambda method, path, body=None: api(method, path, admin, body)
    zones = [call("POST", "/zones", {"zone_name": f"{n} {run}"}) for n in ("Coast", "Lake")]
    regions = {k: call("POST", "/regions", {"zone_id": zones[z]["id"], "region_name": f"{k} {run}"}) for k, z in (("Dar", 0), ("Pwani", 0), ("Mwanza", 1))}
    client = call("POST", "/clients", {"client_name": f"Client {run}", "contact_person": "Test", "phone_1": "0712345678", "address": "Test road"})
    site = lambda name, region: call("POST", "/sites", {"client_id": client["id"], "site_name": f"{name} {run}", "region_id": regions[region]["id"]})
    sites = {name: site(name, "Dar") for name in ("Mall", "Bank", "Closed", "Closing")}
    # More sites than one page of the destination list, so only server search can find Bank (the oldest).
    for i in range(55):
        site(f"Filler {i:02}", "Pwani")
    call("PUT", f"/sites/{sites['Closed']['id']}", {"status": "inactive"})
    call("POST", f"/sites/{sites['Closing']['id']}/request-deactivation", {"reason": "Contract with this client has ended"})
    guard = lambda first, region: call("POST", "/employees", {
        "first_name": first, "last_name": f"T{run}", "nationality": "Tanzanian", "phone_1": "0712345678", "physical_address": "Test road",
        "job_title": "Guard", "region_id": regions[region]["id"]})
    guards = {n: guard(n, r) for n, r in (("Asha", "Dar"), ("Baraka", "Pwani"), ("Chiku", "Dar"), ("Daudi", "Dar"), ("Esta", "Dar"), ("Faraja", "Dar"), ("Gift", "Mwanza"))}
    allocate = lambda name, start: call("POST", f"/allocations/sites/{sites['Mall']['id']}/allocate", {"employee_id": guards[name]["id"], "start_date": day(start)})
    allocate("Chiku", -10)
    allocate("Daudi", -10)
    allocate("Esta", -10)
    kind = next(t for t in call("GET", "/leave-types") if t["name"] == "Annual")
    leave = lambda name, start, end: call("POST", "/leave-requests", {"employee_id": guards[name]["id"], "leave_type_id": kind["id"], "start_date": day(start), "end_date": day(end), "reason": "Family"})
    leave("Faraja", 0, 3)
    leave("Asha", 20, 25)
    email = f"zm-{run}@example.com"
    user = call("POST", "/users", {"email": email, "password": "LocalTest123!", "first_name": "Zone", "last_name": "Manager", "role": "zone_manager"})
    call("POST", f"/users/{user['id']}/zones", {"zone_ids": [zones[0]["id"]]})
    return dict(run=run, sites=sites, zone=zones[0], regions=regions, guards=guards, tokens={"admin": admin, "zone_manager": login(email, "LocalTest123!")})


async def check(browser, role, width):
    s = await asyncio.to_thread(seed)
    run, mall, bank = s["run"], s["sites"]["Mall"], s["sites"]["Bank"]
    name = lambda first: f"{first} T{run}"
    context = await browser.new_context(viewport={"width": width, "height": 800}, timezone_id="America/New_York", reduced_motion="reduce")

    async def local_only(route):
        await (route.continue_() if urlparse(route.request.url).hostname in LOCAL else route.abort())
    await context.route("**/*", local_only)
    await context.add_init_script(f"localStorage.setItem('access_token', {json.dumps(s['tokens'][role])})")
    page = await context.new_page()
    errors, available, site_lists = [], [], []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def on_request(request):
        url = urlparse(request.url)
        if url.path.endswith("/available-guards"): available.append(parse_qs(url.query))
        if url.path == "/api/sites": site_lists.append(parse_qs(url.query))
    page.on("request", on_request)
    shot = lambda n: page.screenshot(path=OUTPUT / f"{role}-{width}-{n}.png")
    row = lambda first: page.locator("tbody tr", has_text=name(first))

    async def fits():
        assert await page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "page scrolls sideways"
        box = await page.get_by_role("dialog").bounding_box() if await page.get_by_role("dialog").count() else None
        assert box is None or (box["x"] >= 0 and box["x"] + box["width"] <= width and box["y"] >= 0 and box["y"] + box["height"] <= 800), box
    spa = lambda path: page.evaluate("p => { history.pushState({}, '', p); dispatchEvent(new PopStateEvent('popstate')); }", path)

    async def open_guards(site):
        await spa(f"/sites/{site['id']}")
        await expect(page.get_by_role("heading", name=site["site_name"]).first).to_be_visible()
        await page.get_by_role("tab", name=re.compile("Guards")).click()
    try:
        # Fill the caches that a transfer must refresh: destination site and Allocations page.
        await page.goto(f"{BASE}/allocations?zone_id={s['zone']['id']}", wait_until="networkidle", timeout=90000)
        available_row = page.locator("div.justify-between", has_text=name("Asha")).last
        await expect(available_row).to_contain_text(name("Asha"))
        await expect(available_row).to_contain_text("AT")  # Initials.
        card = lambda site: page.locator("div.rounded-xl, div.rounded-lg", has=page.get_by_text(site["site_name"], exact=True)).last
        await expect(card(mall)).to_contain_text("Guards deployed3")
        await fits()
        await shot("allocations")
        await open_guards(bank)
        await expect(page.get_by_text("No guards currently allocated")).to_be_visible()

        # Assign: site's region first, region + zone shown, leave notes, date refetch, debounce.
        await open_guards(mall)
        await expect(row("Chiku")).to_contain_text(label(-10, True))
        await page.get_by_role("button", name="Assign Guard").click()
        dialog = page.get_by_role("dialog")
        await expect(dialog.get_by_label("Start Date *")).to_have_value(day(0))  # Tanzania, not the browser's timezone.
        near = dialog.get_by_role("group", name=re.compile("This site's region"))
        await expect(near).to_contain_text(name("Asha"))
        await expect(near).to_contain_text(f"Dar {run} · Coast {run}")
        await expect(near).to_contain_text(f"Leave requested from {label(20)}")
        await expect(dialog.get_by_role("group", name="Other regions")).to_contain_text(name("Baraka"))
        await expect(dialog.get_by_text(name("Gift"))).to_have_count(0 if role == "zone_manager" else 1)
        await fits()
        await shot("assign")
        available.clear()
        await dialog.get_by_label("Search Available Guards").press_sequentially(f"T{run}", delay=40)
        await page.wait_for_timeout(700)
        assert [a.get("search") for a in available] == [[f"T{run}"]], available
        await dialog.get_by_label("Start Date *").fill(day(4))
        await expect(near).to_contain_text(name("Faraja"))  # Back from leave by then.
        assert available[-1]["start_date"] == [day(4)], available
        await dialog.get_by_label("Start Date *").fill(day(0))
        await expect(near.get_by_text(name("Faraja"))).to_have_count(0)

        # Server refusal: shown inline, selection kept. (Someone else allocates Asha first.)
        await near.get_by_role("button", name=re.compile(name("Asha"))).click()
        await asyncio.to_thread(api, "POST", f"/allocations/sites/{bank['id']}/allocate", s["tokens"]["admin"], {"employee_id": s["guards"]["Asha"]["id"], "start_date": day(0)})
        await dialog.get_by_role("button", name="Assign", exact=True).click()
        await expect(dialog.get_by_role("alert")).to_contain_text("already allocated", timeout=8000)
        await expect(dialog).to_contain_text(f"Selected: {name('Asha')}")
        await shot("assign-error")

        # Future start: listed with a badge, can be cancelled.
        await dialog.get_by_label("Start Date *").fill(day(5))
        await dialog.get_by_role("button", name=re.compile(name("Baraka"))).click()
        await dialog.get_by_role("button", name="Assign", exact=True).click()
        await expect(dialog).to_have_count(0)
        await expect(row("Baraka")).to_contain_text(f"Starts {label(5)}")
        table = await page.locator("table").bounding_box()
        assert table["x"] + table["width"] <= width, table  # Dates and actions need no sideways scrolling.
        await row("Baraka").scroll_into_view_if_needed()
        await fits()
        await shot("guards")

        # Transfer: server search beyond the first page, closed sites absent, min date, Bank refreshed afterwards.
        await row("Chiku").get_by_role("button", name="Transfer").click()
        await expect(dialog.get_by_label(re.compile("Transfer Date"))).to_have_attribute("min", day(-10))
        await expect(dialog).to_contain_text("Search to find others")
        site_lists.clear()
        await dialog.get_by_label("Search Destination Site").fill(run)
        await dialog.get_by_label("Search Destination Site").fill("Clos")
        await page.wait_for_timeout(600)
        for hidden in ("Closed", "Closing"):
            await expect(dialog.get_by_role("button", name=re.compile(f"{hidden} {run}"))).to_have_count(0)
        await dialog.get_by_label("Search Destination Site").fill(f"Mall {run}")
        await expect(dialog.get_by_text("No sites found")).to_be_visible()  # Not the current site.
        await dialog.get_by_label("Search Destination Site").fill(f"Bank {run}")
        await dialog.get_by_role("button", name=re.compile(f"Bank {run}")).click()
        await dialog.get_by_role("button", name="Transfer", exact=True).click()
        await expect(dialog.get_by_role("alert")).to_have_text("Reason is required")
        await dialog.get_by_label(re.compile("Transfer Date")).fill(day(-11))
        await dialog.get_by_label("Reason *").fill("Cover")
        await dialog.get_by_role("button", name="Transfer", exact=True).click()
        await expect(dialog.get_by_role("alert")).to_contain_text("Transfer date cannot be before")
        await fits()
        await shot("transfer")
        await dialog.get_by_label(re.compile("Transfer Date")).fill(day(0))
        await dialog.get_by_role("button", name="Transfer", exact=True).click()
        await expect(dialog).to_have_count(0)
        await expect(row("Chiku")).to_have_count(0)
        await open_guards(bank)
        await expect(row("Chiku")).to_have_count(1)
        await open_guards(mall)

        # Remove with a later last day: stays listed with a badge; without a date: gone; upcoming: cancelled.
        await row("Daudi").get_by_role("button", name="Remove").click()
        await dialog.get_by_label(re.compile("Last day on site")).fill(day(3))
        await expect(dialog).to_contain_text(f"until {label(3, True)}")
        await fits()
        await shot("remove")
        await dialog.get_by_role("button", name="Remove", exact=True).click()
        await expect(row("Daudi")).to_contain_text(f"Last day {label(3)}")
        await expect(row("Daudi").get_by_role("button")).to_have_count(0)
        await row("Esta").get_by_role("button", name="Remove").click()
        await dialog.get_by_role("button", name="Remove", exact=True).click()
        await expect(row("Esta")).to_have_count(0)
        await row("Baraka").get_by_role("button", name="Cancel").click()
        await dialog.get_by_role("button", name="Cancel allocation").click()
        await expect(row("Baraka")).to_have_count(0)

        await spa(f"/allocations?zone_id={s['zone']['id']}")
        await expect(card(mall)).to_contain_text("Guards deployed1")
        await expect(card(bank)).to_contain_text("Guards deployed2")
        assert not errors, errors
        print(f"PASS {role} at {width}px", flush=True)
    except Exception:
        await shot("failure")
        print(f"FAIL {role} at {width}px; browser errors: {errors}", flush=True)
        raise
    finally:
        await context.close()


async def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        edge = Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")
        browser = await p.chromium.launch(headless=True, **({"executable_path": str(edge)} if edge.exists() else {}))
        try:
            for role, width in (("zone_manager", 375), ("admin", 1440)):
                await check(browser, role, width)
        finally:
            await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
