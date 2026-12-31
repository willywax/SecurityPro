---
last_updated: 2026-12-31
generated_by: codebase analysis
status: auto-generated — keep in sync when making changes
---

# Known Issues & Tech Debt

Found by reading the code on 2026-09-29. Nothing here has been fixed. IDs are stable references
(`KI-xx`) — keep them when editing and mark resolved items instead of deleting them.

The codebase has no `TODO`/`FIXME` markers; everything below comes from reading the logic.

## Open Issues

### Bugs (confirmed by reading the code)

| ID | Area | Issue | Where |
|---|---|---|---|
| KI-01 | Invoices | `GET /api/invoices/payments` is unreachable: it is declared after `GET /{invoice_id}`, so `"payments"` is parsed as a UUID → 422. (`paymentService` is unused, so it's latent.) | `routers/invoices.py` |
| KI-02 | Employees | `POST /employees/{id}/upload-document` builds `EmployeeDocument(document_name=…, file_path=…)` — those columns don't exist → TypeError/500; `DocumentResponse` also expects missing fields. `employeeService.uploadDocument` still points at it (unused by pages). | `routers/employees.py:2176` |
| KI-03 | Payroll | Bulk create calls `generate_payroll_id()` per entry without `flush()` (sessions use `autoflush=False`) → **every entry in one bulk call gets the same `payroll_id`**. No unique constraint, so duplicates persist silently. | `routers/payrolls.py` `create_bulk_payroll` |
| KI-04 | All modules | "max + 1" ID generators sort **strings** descending. Sites use 3-digit padding: after `SITE999`, `"SITE999" > "SITE1000"`, so every new site gets `SITE1000` (duplicates). Same failure at 9 999 for EMP/G/CON/CLT/PAY/INV. Concurrent creates can also produce duplicates (no unique constraints). | `generate_*_id` in clients, sites, employees, contracts, payrolls, invoices |
| KI-05 | Contracts | Legacy `POST/PUT /employees/{id}/contracts` bypass lifecycle rules: can create a second `active` contract (then `scalar_one_or_none()` in `get_active_contract`, extend, offboard → `MultipleResultsFound` 500), number contracts by `count + 1` (collides with `CON` max+1 numbering), accept any `contract_type` string into a native enum (500 on invalid value), ignore `allowances`/`notes`. `DELETE` removes contracts of any status. | `routers/employees.py:1868–1995` |
| KI-06 | Assets | Employee asset APIs compute `is_overdue` from `return_status`, which `POST /issuances/{id}/return` never updates → items fully returned through the Issuances page still show as overdue/pending on the employee's Assets tab and are treated as outstanding by offboarding's pre-selection. | `employees.build_employee_asset_issuances`, `issuances.return_asset` |
| KI-07 | Inventory | Write-off with `reference_issuance_id`: availability is checked **before** releasing the issued units (writing off a lost issued item fails when no spare stock exists), `issued_count` is reduced by the issuance's full `quantity_issued` (not outstanding), and only `status == "active"` issuances are marked lost (partially returned ones are ignored). | `routers/inventory.py` `write_off` |
| KI-08 | Allocations | **Resolved 2026-12-31.** The guard picker and allocate share the same checks, including active guard. Was: `GET /allocations/available-guards` filters only `availability_status = available`; offboarding sets guards to `available`, so **resigned/terminated/absconded employees appear as allocatable**, and `allocate_guard` doesn't check `employment_status` either. | `routers/allocations.py`, `employees.offboard_employee` |
| KI-09 | Allocations | **Resolved (checked in code since guard leave; confirmed 2026-12-31).** Was: Transfer doesn't check that the destination site is active. | `routers/allocations.py` `transfer_guard` |
| KI-10 | Employees | New employees get no `employment_periods` row (only migration `f1a2…` back-filled existing ones) → `current_period_id` is NULL, offboarding records no period, and rehire creates period #2 with no period #1. | `employees.create_employee`, `offboard_employee`, `rehire_employee` |
| KI-11 | Deletes | Hard deletes fail or cascade unexpectedly: deleting an employee with allocation/transfer history → 500 (ORM NULLs NOT NULL FK); deleting a site with allocations → 500; deleting a client with invoices/payments or allocated sites → 500; deleting a site cascades its `invoice_sites` (invoice totals become stale) and daily logs. Client/Site delete buttons have no confirmation. | employees/sites/clients routers; `ClientDetail.js`, `SiteDetail.js` |
| KI-12 | Auth | Login compares email case-sensitively, while the users API lower-cases emails → a user whose address is typed with capitals can't log in unless they type it in lowercase. `users.email` is **globally** unique but the API checks per-org → cross-org duplicate hits an IntegrityError 500. | `routers/auth.py`, `routers/users.py` |
| KI-13 | Auth (frontend) | No refresh-token flow: access tokens last 30 min and any 401 logs the user out. `remember_me` is ignored. Refresh tokens are never rotated or pruned. | `lib/api.js`, `AuthContext.js`, `routers/auth.py` |
| KI-14 | Sites | Setting `status: inactive` via `PUT /sites/{id}` (offered in the site edit form) bypasses the deactivation approval workflow and leaves guards allocated to an inactive site. | `routers/sites.py`, `SiteDetail.js` |
| KI-15 | Daily logs | Site dropdowns on DailyLogsPage and SubmitDailyLogPage call `siteService.getAll()` with the default `page_size=50`, so orgs with >50 sites can't select the rest. Similar caps: users page (100), payroll employees (100), invoice clients (100), site transfer dropdown (200). | pages listed |
| KI-16 | Employees (frontend) | `normalizeEmployee` sets `date_left = hire_date`, and `mapEmployeePayload` falls back to `date_left` for `hire_date`. | `services/employeeService.js` |
| KI-17 | Notifications | Unread badge is computed from the latest 20 notifications only; `requires_action` is never cleared after a request is approved/rejected; `unread-count` loads all rows to count them. | `Header.js`, `routers/notifications.py` |
| KI-18 | Offboarding | `assets_outstanding` is counted from the in-memory list after processing but is based on `return_status` (see KI-06); offboarding is allowed with assets still outstanding by design, but there is no follow-up tracking. | `employees.offboard_employee` |
| KI-19 | Dates | Frontend date defaults use `new Date().toISOString()` (UTC). Between 00:00 and 03:00 in Tanzania (UTC+3) forms default to yesterday. Backend uses server-local `date.today()` (UTC on Cloud Run). | many pages; routers |

### Security gaps

| ID | Issue | Where |
|---|---|---|
| KI-20 | Most write endpoints have **no role check**: any authenticated user (including `zone_manager`) can create/update/delete employees, clients, sites, zones, regions, payroll, invoices, inventory, contracts (except extend). Frontend hiding is the only barrier. | most routers — see API.md matrix |
| KI-21 | Zone scoping only on list endpoints: zone managers can read any detail by ID (`/employees/{id}` and all sub-resources, `/sites/{id}`, `/clients/{id}`, `/zones/{id}`, `/regions/*`, allocation reads, `/dashboard`, `/reports/contract-expiry`, payroll, invoices, inventory). | multiple routers |
| KI-22 | `GET /api/employees/{id}/photo/view` needs no auth and no org check (redirects to a signed photo URL for any employee UUID). | `routers/employees.py:2367` |
| KI-23 | `GET /api/regions/test` is an unauthenticated debug endpoint. | `routers/regions.py` |
| KI-24 | `JWT_SECRET_KEY` falls back to a hard-coded string; `CORS_ORIGINS` defaults to `*` with `allow_credentials=True`. | `utils/auth.py`, `server.py` |
| KI-25 | Seed runs on every startup and creates `admin@securityops.com` / `Admin123!` if the demo org slug doesn't exist (e.g. a fresh production DB). | `seed.py`, `server.py` |
| KI-26 | Role changes and user deactivation don't take effect until the current access token expires; `/auth/refresh` doesn't re-check `is_active`. | `utils/auth.py`, `routers/auth.py` |
| KI-27 | **Resolved 2026-11-03.** The four tracked `backend/securitypro_backup*.sql` files were 0 bytes (no data leaked); they, the tracked logs, one upload photo and pip-redirect files were removed and ignored. Older git history may still hold the photo. | repo |
| KI-28 | Several helper lookups fetch by primary key without `org_id` (e.g. `enrich_site` client/region/zone, payroll employee lookup, `/photo/view`, issuance lookup in inventory write-off). IDs come from same-org rows today, but the pattern is fragile. | various |
| KI-29 | No password policy, login rate limiting or lockout; forgot-password is a placeholder. | `routers/auth.py`, `routers/users.py` |

### Incomplete implementations

| ID | Item |
|---|---|
| KI-30 | **Partially resolved 2026-11-03:** scoped Events list/detail/create and UI now exist. ZM dashboard still returns hard-coded `open_events: 0`, `recent_events: []`, `pending_asset_requests: 0`, `pending_requests: []`. |
| KI-31 | Payments: backend-only (create + broken list), no UI; payment allocations don't validate amounts or update invoice status; no invoice balance tracking. |
| KI-32 | Forgot password sends nothing; no reset-token model. |
| KI-33 | `/settings` route is a placeholder page; header search input does nothing. |
| KI-34 | No approval workflows except site deactivation: contract create/extend, payroll approval, write-offs (`approved_by` optional/unvalidated) are immediate. |
| KI-35 | Payroll/invoice status transitions are only enforced by which buttons the UI shows; the API accepts any status and edits in any status (paid payrolls/invoices are editable). Nothing marks invoices overdue automatically. |
| KI-36 | Contract expiry runs only at process startup and on the manual endpoint — no scheduler. |
| KI-37 | General custom permissions remain unimplemented. The system site-manager policy is now seeded in `roles`; enforcement uses the site-manager dependency and existing role checks. |
| KI-38 | **Fixed 2026-11-05.** Stores are now created and edited through `POST/PATCH /api/stores` (admin/director/hr). Item create without `store_id` still uses the oldest store and returns "Store not configured" only when the org has none. |
| KI-49 | **Fixed 2026-11-06 (Phase 3, Stage A backend).** Store totals (`GET /store`, `/stores`), the dashboard counter, the issuances summary and the reconciliation report now include individually tracked units. Store `total_units`/`total_value` use the item `current_count` statuses (in_store, issued, damaged); lost and absconded are separate counters. The item list/detail numbers were already derived (Phase 2). Stage B UI tiles now explicitly label count items, units and combined outstanding; store lost/absconded figures remain separate. See KI-57 to KI-60 for what stays different. |
| KI-50 | **Fixed 2026-11-06 (Phase 2, backend).** Individual kit items now count as held when the guard holds at least one `issued` unit (overview, completion, employee list score and `kit_status` filter). Lost and absconded units do not count. |
| KI-51 | `PUT /regions/{id}` applies `exclude_none`, so no field (notes, `region_code`) can ever be cleared back to null. `region_code` is deliberately immutable once used, but the quirk also blocks clearing a never-used code. |
| KI-52 | **Fixed 2026-11-06 (Phase 3, Stage A backend), by design not by mirroring.** Units are still **not** written to `inventory_issuances` / `inventory_transactions` / `written_off_register` (the unit event log, now with holder and store names plus the replacement chain, is their history). Instead the issuances summary, the dashboard `outstanding_assets`, store totals and `POST /reports/employee-assets` read `asset_units` directly. The inventory transaction history and the written-off register still do not list units. | `utils/asset_unit_reports.py`, `routers/issuances.py`, `reports.py`, `dashboard.py`, `store.py` |
| KI-53 | Unit endpoints take the **client's local date** (`issue_date`, `return_date`, `absconded_date`) and never default it, but the server can only compare it to its own UTC date (KI-19): a date more than 1 day ahead of UTC is rejected, so "future" is checked with a 1-day tolerance. Offboarding a guard whose `last_working_date` is before a held unit's issue date needs an explicit `unit_return_date` (400 otherwise). The count flows still default dates to the server date. | `utils/asset_units.py` |
| KI-54 | **Fixed 2026-11-06 (Phase 2, Stage B).** The employee Assets tab issues individual items by unit code, shows held units, and the Return and Offboard modals handle units. See KI-56 for what was not verified in a browser. |
| KI-55 | In the Phase 2 DB test the 8-way parallel issue of one unit passes even without the row lock (single event loop serialises the requests); only the overlapping multi-unit case proves the lock (mutation-checked 2026-11-06). Real two-process concurrency is Unverified. | `tests/test_asset_units_issue_db.py` |
| KI-56 | The Phase 2 frontend (issue by code, held units, return/offboard unit handling, derived tiles, recover/abscond actions) passes `npm run build` and its API calls are covered by the backend tests, but it was **not click-tested in a browser** (no browser tool in the session): layout, the debounced lookup, the store pickers and the role-gated controls as `zone_manager` are Unverified. | `frontend/src/components/employees/`, `ItemUnitsPanel.jsx` |
| KI-57 | Issuances summary: `total_issued` and `total_returned` still count **issuance rows (bulk) only**. Units have no per-row issued/returned quantities, so only `total_outstanding`, `total_value_outstanding` and the new `unit_outstanding` / `unit_value_outstanding` include them. A legacy `status_filter` other than `active`/`all` hides units. | `routers/issuances.py` `add_unit_totals` |
| KI-58 | Legacy `GET /store` returns only the **oldest** store of the org, so its unit totals cover that store only (often the central one, which a zone manager cannot see: they get bulk figures only). Per-store unit figures (`owned_unit_count`, `issued_unit_count`, `lost_unit_count`, `absconded_unit_count`, `unit_value`) are in `GET /stores`. | `routers/store.py`, `stores.py` |
| KI-59 | Scope differs by endpoint on purpose: the unit pages/list/labels are scoped by the **unit's store** zone, while the issuances summary, the dashboard counter and the reconciliation report place issued/absconded units by the **holder's** zone (lost units by the store's). A zone manager can therefore see the code of a unit held by their own guard in the report that `GET /asset-units/by-code/{code}` answers 404 for (its store is in another zone). Also, `GET /dashboard` adds zone-scoped units to an org-wide bulk figure for zone managers (the bulk part was never scoped). | `utils/asset_unit_reports.py`, `routers/asset_units.py`, `dashboard.py` |
| KI-60 | Label feed `GET /asset-units/labels` is capped at 500 rows (`truncated=true` above that); Stage B now shows a visible "Selection truncated, narrow your selection" warning and blocks partial-batch printing. Sites holding units, and units issued to sites in general, are not part of the employee reconciliation report; they are only in the issuances unit totals. | `routers/asset_units.py` |

### Deployment, environment and test gaps (added 2026-11-03)

| ID | Severity | Issue | Where |
|---|---|---|---|
| KI-39 | High | **Mitigated in the new pipeline, not yet verified (2026-11-03).** The app image still never runs Alembic, but `deploy.yml` has a migration gate: the backend is not deployed unless production is at the Alembic head, and `-RunMigrations` applies migrations first. The old manual `gcloud` path (DEPLOYMENT_GUIDE.md) still has no gate. Close after the first successful pipeline run. | `.github/workflows/deploy.yml`, `backend/Dockerfile` |
| KI-40 | High | **Fixed in the new pipeline, not yet verified (2026-11-03).** The pipeline deploys with `--image` only, so service env vars/secrets are preserved. The old `gcloud run deploy --set-env-vars` commands in DEPLOYMENT_GUIDE.md still replace all env vars and omit `CORS_ORIGINS`/`MEDIA_CDN_BASE_URL` (CORS may fall back to `*`, KI-24). Unverified what is set on the live service. Close after the first pipeline run. | `.github/actions/cloudrun-release/action.yml`, `DEPLOYMENT_GUIDE.md` |
| KI-41 | Medium | **Replaced 2026-11-03.** `deploy.yml` is now the real release pipeline (manual trigger from `emergent`, Workload Identity Federation, `production` environment gate). It has never run. | `.github/workflows/deploy.yml` |
| KI-48 | Medium | The release pipeline is untested: expect first-run fixes (deployer IAM roles, Cloud Build permissions, `docker pull` from `gcr.io`, `python -m alembic` inside the image, `jq`/`gcloud` output shapes). The migration gate needs the production `DATABASE_URL` stored as a GitHub `production` environment secret and Neon reachable from GitHub runners. Start with `deploy.ps1 -Service frontend`. `bash -n deploy.sh` was not run (blocked by the Claude hook). | `.github/`, `docs/DEPLOYMENT.md` |
| KI-42 | High | `backend/.env` is the production DB, loaded implicitly by `db/session.py` and `alembic/env.py`; root `docker-compose.yml` loads it too and mounts the source with `--reload`. Mitigated for Claude by `.claude/hooks/guard.py`, not for humans. | `backend/db/session.py`, `backend/alembic/env.py`, `docker-compose.yml` |
| KI-43 | Medium | Integration tests assume pre-existing employees/clients/contracts. Against an empty seeded Docker DB (2026-11-03): 68 passed, 11 failed, 34 errors, 32 skipped (re-measured 2026-11-05 with the asset-unit changes: 70 passed, 11 failed, 34 errors, 32 skipped; the 2 extra passes were not investigated). `httpx` was missing from `requirements.txt` (added 2026-12-16 with the SMS module); `aiosqlite`, needed by `test_leave.py`, is still only installed by CI, so a fresh local venv fails those 7 tests with ModuleNotFoundError. Only 3 files run offline. | `backend/tests/`, `backend/requirements.txt` |
| KI-44 | Low | Runtime mismatch: Docker image uses Python 3.11 / Node 18; local venv is Python 3.13 and Node 25. Effects Unverified. | `backend/Dockerfile`, `frontend/Dockerfile` |
| KI-47 | Low | `employee_status_history` caveats: (a) the backfill row of an employee who already had several periods is tagged with the latest period number, and earlier transitions are not reconstructed; (b) the PUT `/employees/{id}` status edit is logged with reason "Status edited manually" and does not touch employment periods, so the timeline can show a status with no matching period change; (c) new employees still get no `employment_periods` row (see DATABASE.md), so the timeline synthesises their period 1 from the log and shows no dates for it; (d) "Period X of Y" in the header is always N of N because the current period is by definition the latest. | `routers/employees.py`, `components/employees/EmploymentTimeline.jsx` |
| KI-46 | **Critical** | A full production Neon connection string (user and password) is hard-coded in the tracked script `backend/backup_db.py`, and is therefore in git history and any clone. Not fixed during setup (application code untouched). Action for the owner: rotate the Neon database password, then make the script read `DATABASE_URL` from the environment. Use `git log -- backend/backup_db.py` to see how long it has been exposed. Separately, `backend/.env` was committed on 2026-03-19 (commits `eb2c2e8`, `1a909ee`) and deleted in `3787f27`: treat any secret that existed then (JWT secret, DB, GCS) as exposed in history and rotate if still in use. | `backend/backup_db.py`, git history |
| KI-45 | Low | Stale tracked files: `backend/FINAL_STATUS.md`, `MIGRATION_*.md` (Mongo era), `test_result.md`, `test_reports/`, `memory/PRD.md`, `design_guidelines.json`, `.emergent/`. | repo root, `backend/` |

### Bulk SMS, Part 1 (added 2026-12-16)

| ID | Severity | Issue | Where |
|---|---|---|---|
| KI-65 | Medium | **Unverified: Cloud Run CPU mode.** Nothing in the repo sets `--no-cpu-throttling`/`--min-instances`, so the backend is presumed to have CPU only during requests (Cloud Run default). The SMS design relies on that assumption (no work after a response). Check the live service annotation `run.googleapis.com/cpu-throttling`. | `docs/DEPLOYMENT.md`, `utils/sms_dispatch.py` |
| KI-66 | Medium | **Scheduled SMS need an external trigger.** `POST /api/sms/dispatch` must be called every minute by Cloud Scheduler with `X-Dispatch-Token`; not set up. Until it is, scheduled campaigns (and send-now campaigns larger than one request's ~20 s budget, e.g. many distinct personalised texts) only progress when someone calls `POST /sms/campaigns/{id}/process`. | `routers/sms.py`, `docs/DEPLOYMENT.md` |
| KI-67 | Medium | **Unverified: Unicode encoding.** Beem's `/v1/send` docs document only `encoding: 0` (GSM); Unicode text (e.g. `ç`, emoji) is sent with 0 as well and is assumed to be handled by the platform. Segment counts for Unicode (70/67) are our estimate; confirm with a real send to a test phone before relying on them for billing. | `services/beem.py` |
| KI-68 | Low | Beem returns only counts (`valid`, `invalid`) per request, with one `request_id` per batch. Rows of an accepted batch are all marked `sent`; Beem-rejected numbers inside it are only visible as `sms_campaigns.provider_invalid_count`. Per-number status needs delivery reports (Part 3, pull by `request_id` + `dest_addr`). | `utils/sms_dispatch.py` |
| KI-69 | Low | By design, an SMS whose outcome is unknown (read timeout, or the instance stopped after the claim) is marked `failed` and never retried, to avoid duplicates; it may in fact have been delivered. HTTP 500 from Beem is also not retried (only 502/503/504 and connect errors are). | `services/beem.py`, `utils/sms_dispatch.py` |
| KI-71 | Medium | **SMS UI (Part 2) not click-tested.** `/sms`, `/sms/new`, `/sms/:id` pass `npm run build` and the helper tests (`src/utils/sms.test.mjs`), but were not exercised in a browser against a running backend, as admin or zone manager (layout, debounced review, confirm dialog, CSV downloads, polling). Known limits by design: the employee checkbox list shows at most 500 rows (use "select all matching"); with a site chosen it lists that site's current guards and ignores type/zone/region; the clients list shows the first 100 matches (search to narrow). | `frontend/src/pages/Sms*.js` |
| KI-70 | Low | The real provider has never been called from this code (all tests use `httpx.MockTransport` or dry-run). Field names follow docs.beem.africa (OpenAPI `sms.json`, read 2026-12-16). First live use: set `SMS_DRY_RUN=false` with a registered sender ID and send to a test number. | `services/beem.py` |

## Tech Debt

### Dead / legacy code
- `backend/routers/assets.py` and `backend/models/asset.py` (tables dropped in `d2e3f4a5b6c7`);
  `frontend/src/pages/AssetList.js`, `AssetDetail.js`, `services/assetService.js`;
  `backend/tests/test_assets.py` tests the dead router.
- `backend/models/__init__.py` — Mongo-era Pydantic classes ("MongoDB Models"), unused. It runs on every
  `import models.*`.
- `backend/schemas/` — only `auth.py`/`base.py` are used; every router defines its own schemas.
- `backend/crud/` — empty package. `tests/` at repo root — empty package.
- Unused frontend code: `hooks/useSubmit.js`, `components/common/DeleteButton.jsx`, `hooks/use-toast.js`
  + `components/ui/toast*.jsx` (app uses sonner), `services/paymentService.js`,
  `employeeService.saveContract/deleteContract/uploadPhoto/uploadDocument`, shadcn `pagination`, `form`
  (react-hook-form/zod never used), recharts, date-fns (barely).
- CRA leftovers: `frontend/craco.config.js`, `frontend/plugins/health-check/`, `public/index.html`,
  `REACT_APP_BACKEND_URL` fallback in `lib/api.js`.
- Legacy local-disk upload endpoints (`/upload-photo`, `/upload-document`), `employees.profile_photo`,
  `employee_documents.name/file_url/expiry_date`, `employees.postal_address`, `employees.region` /
  `sites.region` free-text columns alongside `region_id`.
- One-off scripts in `backend/` (`check_*.py`, `create_*.py`, `full_reset_db.py`, `verify_zones.py`,
  `test_regions.py`, `test_simple_regions.py`, `backup_db.py`) and stray pip-redirect files
  `backend/=0.29.0`, `backend/=1.13.0`, `backend/=2.0.0`.
- `README.md` describes the original MongoDB setup and a nonexistent `.env.example`; there is no
  `backend/.env.example`. `memory/PRD.md` is partly stale.

### Inconsistencies
- Two "zone manager" concepts: `zone_managers` (employee + job title "Zone Manager", display only) vs
  `user_zone_assignments` (actual access). Easy to confuse.
- Role sets are duplicated and inconsistent: site approvers `{admin, director, manager}` (includes legacy
  `manager`, excludes `hr`); contract extenders `{admin, hr, zone_manager}` (excludes `director`); guard kit
  `{admin, director, hr}`; users `{admin, director}`. Frontend re-declares each set locally.
- Two overlapping issuance status fields (`status` vs `return_status`) maintained by different code paths.
- Two asset-issue endpoints (`POST /issuances` and `POST /employees/{id}/assets/issue`) and two
  return paths (`/issuances/{id}/return` vs employee bulk-return) with different side effects.
- Enum storage is mixed (UPPERCASE names vs lowercase values; native vs VARCHAR); types
  `employment_status`, `availability_status`, `departure_reason` contain both cases.
- Response shapes differ: paginated `{<plural>, total, …}`, bare arrays, `{items, total}` (inventory),
  `{write_offs, total, total_value}`; some services unwrap, others don't.
- Payroll route is `/payroll` (singular) while the router file/model are `payrolls`.
- Invoice dates stored as strings; money as floats.
- Pages mix React Query services and direct `api` calls with local state (Payroll*, Invoice*).
- Code style varies widely: `daily_logs.py`, `DailyLogDetailPage.js`, `SubmitDailyLogPage.js` are written
  as dense one-liners, unlike the rest of the codebase.
- `db/base.py` omits `Notification`; the model omits `uq_guard_kit_items_org_item` → Alembic autogenerate
  would propose destructive diffs.
- `UPLOAD_DIR = Path("/app/backend/uploads")` in `employees.py` (Docker-era path) vs `server.py` mounting
  `<backend>/uploads` — legacy photo paths differ between local dev and containers.
- Dependencies: `python-dateutil` is imported (`contracts.py`) but not declared (arrives via pandas);
  `pyjwt`, `boto3`, `pandas`, `numpy`, `jq`, `typer`, `requests-oauthlib` are installed but unused in app
  code; `emergentintegrations` in dev requirements.
- `GCS_PROJECT_ID` is documented and passed by deploy scripts but never read.

### Hardcoded values that could be config
- Access/refresh token lifetimes (30 min / 7 days), signed URL expiry (60 min), upload limits (5 MB /
  20 MB), allowed MIME types, contract durations (3 | 6), extension range (1–24), contract-expiry windows
  (7 / 30 days), completion thresholds (75 / 100), Tanzanian phone regex and 20-digit NIN rule, currency
  "TZS", org default accent colors, notifications list limit (20), default admin credentials in seed,
  "Zone Manager" job-title string, Unsplash login background URL, "Lakezone Operation System" / "Opsys"
  branding strings.

### Missing error handling / validation
- No global exception handler; unexpected DB errors surface as bare 500s.
- `generate_*_id` swallow `ValueError` and restart at 0001 (silent duplicates).
- Payment `invoice_allocations` is `List[dict]` — missing keys raise `KeyError` → 500.
- Invoice update/status and payroll update perform no state validation.
- Employee `PUT` skips phone/NIN validators that `POST` enforces.
- Site transfer dropdown and many selects silently truncate at page-size limits.
- No React error boundary; a render error blanks the page.

### Testing
- Only `backend/tests/test_daily_logs_two_shift.py` is a self-contained unit test; the rest are HTTP
  integration tests against a live server (`REACT_APP_BACKEND_URL`), and `test_assets.py` targets a
  removed module. No frontend tests; no lint script; no CI test step found.

## Performance Notes

### Slow queries / endpoints
| Endpoint | Problem |
|---|---|
| `GET /api/daily-logs`, `GET /api/daily-logs/sites/{id}` | **N+1**: 2 extra queries per log (attendance + incidents) and loads full attendance rows just to count them; **no pagination**; **no default date range** (scans all history); frontend renders all rows. No `(org_id, log_date)` / `(org_id, zone_id, log_date)` composite indexes. |
| `GET /api/employees` | Loads **every** matching employee, computes the 8-section completion for all of them (≈7 aggregate queries) and slices in Python — cost grows with roster size on every page view. `page_size` up to 500. |
| Employee lists / allocations / detail | `photo_url` is signed **per row**. With key-file credentials this is local CPU; with ADC (Cloud Run without a key) every `get_signed_url` calls `google.auth.default()` + `credentials.refresh()` → a network round-trip per employee. Setting `MEDIA_CDN_BASE_URL` avoids signing for photos. |
| `GET /api/payroll` | N+1: employee + zone query per row. |
| `GET /api/invoices` | N+1: client query per row. |
| `GET /api/users` | N+1: employee query per row. |
| `GET /api/regions/{id}` | N+1 zone-name lookups per transfer-history row. |
| `GET /api/employees/{id}/issued-assets` | N+1 item + asset-type lookups per issuance. |
| `GET /api/dashboard/zone-manager` | 4 queries per assigned zone plus ~8 counts. |
| `GET /api/dashboard` | ~11 sequential queries (fine now, not cached). |
| `GET /api/store` | Loads all active items to sum totals in Python. |
| `GET /api/inventory`, `GET /api/issuances`, `GET /api/write-offs`, `GET /api/allocations/available-guards`, `GET /api/regions`, `GET /api/zones` | Unpaginated. |
| `EmployeeDetail` page | Fires ~14 queries on mount (every tab's data) instead of per active tab; `issued-assets`, `assets` and `assets-overview` overlap. |
| Notifications bell | Polls every 30 s per open tab. |

### Indexes in place
See [DATABASE.md](DATABASE.md) per table. Highlights: `org_id` on every table; FK indexes on most child
tables; composite indexes from `d5e6f7a8b9c0` on employees `(org_id, employment_status)`,
`(org_id, availability_status)`; sites `(org_id, status)`; allocations `(site_id, status)`,
`(employee_id, status)`; contracts `(employee_id, status)`, `end_date`; user zone assignments
`(user_id, status)`; daily logs `(site_id, log_date)` + unique `(org_id, site_id, log_date)`; attendance
unique `(log_id, employee_id)`.

### Missing indexes (by query pattern)
- `inventory_issuances (issued_to_type, issued_to_id)` — used by every employee-asset, kit, completion and
  report query.
- `daily_logs (org_id, log_date DESC)` and `(org_id, zone_id, log_date DESC)` — list ordering/filtering.
- `notifications (user_id, is_read, created_at)`.
- `payrolls (org_id, payroll_month)`; `invoices (org_id, issue_date)`, `invoices (org_id, status)`.
- `employee_documents (employee_id, gcs_path)`/`(org_id, gcs_path)` for signed-URL authorization lookups;
  `employees (org_id, photo_path)`.
- `refresh_tokens` grows forever (no cleanup job).

### Neon / Cloud Run cold starts
- In place: `pool_pre_ping=True`, `pool_recycle=300`, pool 5 + overflow 10, single uvicorn worker.
- Not in place: Cloud Run `--min-instances` (deploy scripts set only memory/cpu), any warm-up/keep-alive
  ping, Neon pooler-specific settings.
- Each cold start runs `seed_database()` (several queries) and a contract-expiry scan across **all orgs**
  before serving traffic, which adds to first-request latency — on top of Neon compute resume time.

### Frontend caching
- Global React Query `staleTime` 5 min, `refetchOnMount: false`, `refetchOnWindowFocus: false`,
  `gcTime` 10 min. Most list pages don't keep previous data while paging (only IssuancesPage uses
  `placeholderData`), so page changes flash a full-page spinner. Only EmployeeReportResultsPage uses
  skeleton loaders.


### Phase 3 frontend verification (2026-11-06)

- **KI-61:** Stage B is **not click-tested** (admin/zone_manager browser navigation, label popups, localStorage persistence, and replacement-chain navigation). Production build and focused Node print tests pass; scoped lookup, labels, history and report APIs pass Docker-backed tests.
- **KI-62:** **Real A4 print not verified**. Printer scaling, label alignment, text readability and browser pagination need a real calibration sheet. Use Print test sheet (SAMPLE codes), actual size/100%, A4, no browser headers/footers before printing stock labels. Scanning is cancelled; Phase 4 is not planned. Unit codes are typed by hand; QR generation and its dependency have been removed.

### Site form client picker (2026-12-04)

- **KI-63 (resolved 2026-12-04):** The client dropdown on the site form did not open for any role: `PermissionGate` sat between `PopoverTrigger asChild` and its button and dropped the click handler. The gate now wraps the trigger. Regression check: `frontend/src/pages/SiteDetail.test.mjs`.
- **KI-64:** `GET /clients` only returns clients that already have a site in a zone manager's zones, so a zone manager cannot pick a brand-new client when creating its first site.


### Guard allocation rules (2026-12-31)

- **Resolved:** wrong-site removal released the guard; transfer put the guard on both rosters on `transfer_date`; the picker and allocate disagreed; any future leave blocked allocation; future-dated changes applied at once. Tests: `backend/tests/test_allocations_db.py`.
- **KI-72:** `current_site_id`/`availability_status` catch up with scheduled changes only at server startup or on the org's next allocate/transfer/deallocate. Until then employee filters and counts, reports, SMS recipients, asset-issue lists and site-manager scope use the old site (employee responses, site guards and duty rosters are right). Needs a daily scheduled job. The zone-manager dashboard's `allocation_gaps` counts `active` rows whatever their dates.
- **KI-73 (resolved 2026-12-31):** Transfer accepted a destination with a pending deactivation request; it is now refused, like allocate.
- **KI-74 (resolved 2026-12-31):** The site guards list hid guards who had not started yet. `include_upcoming=true` lists them and the site page shows "Starts …".
- **Resolved 2026-12-31 (UI):** the transfer dialog could not list sites (`page_size=200` is above the API limit of 100); `AllocationsPage` showed blank guard names; allocation dates defaulted to UTC (KI-19 stays open for other pages).
- **KI-76:** "Manage Guards" on `AllocationsPage` links to `/sites/:id?tab=guards`, but `SiteDetail` ignores `tab` and opens on Info.
- **KI-77:** React Query runs with `refetchOnMount: false`, so `invalidateQueries` does not refresh pages that are not open; they stay stale for up to 10 minutes. Fixed for allocations only (`refreshAllocations` in `SiteDetail`).
- **KI-75:** `test_employee_status_history.py` fails with "Event loop is closed" when it runs after another file that uses the shared engine (e.g. `test_site_manager_scope.py`); it passes in the documented order.
- Migration `f3a6c8e1b5d9` stops if production holds guards with more than one active allocation; whether it does is unknown.

### Guard leave rollout (2026-12-16)

- The backend now derives employee on_leave/overdue_return and display_status, with leave workflow and relief cover. Existing legacy employment_status=on_leave rows are not backfilled; HR must reconcile them against actual employment records. Direct new writes of that enum value are rejected.
- Frontend (parts 1 and 2, 2026-12-16/17): leave page, plus leave state on the employee list/page, site guards, the site allocate picker, daily-log submission and offboarding. Daily-log submission now builds rows from the duty roster, so a site with a guard on leave no longer fails with "Attendance guard is on leave" (that failure existed between the backend release and part 2). Permanent allocation lists retain the guard.
- Part 2 leave views load all pending+approved requests the user can see (no server-side date filter) and fetch cover per guard on leave; fine for current volumes, a candidate for a summary endpoint later. `AllocationsPage` (read-only overview) does not list guards on leave.
- `LEAVE_ROLES`/`APPROVE_ROLES` live in `frontend/src/utils/leave.js` (part 1) rather than `constants/userRoles.js`; part 2 reuses them. Move them when leave code is next touched.
- A guard whose leave has ended but has no recorded return (overdue) is on the server duty roster and can be marked absent; the UI labels them "Return overdue" elsewhere.
- Entitlement calculations, balance warnings and payroll integration are deliberately deferred. Existing payroll finalization/edit issues (KI-35) remain unchanged. See BUSINESS_RULES.md for the documented future requirements.
- The fast leave suite uses in-memory SQLite; the separate small PostgreSQL test checks seed idempotence and concurrent overlap rejection.
