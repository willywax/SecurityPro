# SecurityPro

Multi-tenant back-office SaaS for Tanzanian security-guard companies (branded "Opsys"): employees, contracts,
zones/sites/clients, guard allocations, daily logs, inventory/guard kit, payroll, invoices.
FastAPI + async SQLAlchemy + PostgreSQL (Neon) backend, React 19 + Vite frontend, Cloud Run + GCS.

## Production safety (read first)
- **`backend/.env` is the PRODUCTION database (Neon).** `db/session.py` and `alembic/env.py` call `load_dotenv()`,
  so any server start, `alembic`, seed, script or integration test run without an explicit `DATABASE_URL`
  touches production. A hook blocks those commands unless `DATABASE_URL=` points at localhost.
- Develop and test against the disposable Docker DB only (below). Never read `.env` / `gcs-key.json`.
- Never run `gcloud`, `deploy.*`, `quick-update.ps1`, or `git push`. Production migrations are run by the human.
  Releases: the human runs `.\deploy.ps1` (or `./deploy.sh`), which pushes and starts the GitHub Actions pipeline
  (`.github/workflows/deploy.yml`, never run yet: KI-48). Details: `docs/DEPLOYMENT.md`.
- Everything must keep working: employee data with contracts, assets, allocations, zones, payroll, invoices.
  See "Definition of done".

## Verified commands (Windows; Git Bash syntax; run from repo root)
```
docker compose -f docker-compose.test.yml up -d --wait     # test DB on :5433 (tmpfs, disposable)
export DATABASE_URL="postgresql+asyncpg://test:test@localhost:5433/securitypro_test"   # every shell, always
cd backend
venv/Scripts/alembic.exe upgrade head                      # full chain builds from scratch on the test DB
venv/Scripts/alembic.exe heads                             # must print exactly one head (currently f3a6c8e1b5d9)
venv/Scripts/python.exe -m pytest tests/test_daily_logs_two_shift.py tests/test_leave.py tests/test_leave_db.py tests/test_allocations_db.py tests/test_daily_logs_list.py tests/test_issuance_filters.py tests/test_employee_status_history.py tests/test_site_manager_scope.py tests/test_asset_unit_rules.py tests/test_asset_unit_issue_rules.py tests/test_asset_units_db.py tests/test_asset_units_issue_db.py tests/test_asset_unit_reports.py tests/test_asset_unit_reports_db.py tests/test_employee_asset_report.py tests/test_sms_rules.py tests/test_beem_client.py tests/test_sms_db.py -q
venv/Scripts/python.exe -m uvicorn server:app --port 8000 --reload   # startup seeds the test DB (admin@securityops.com)
cd ../frontend && npm run dev                              # Vite :5173, VITE_API_URL defaults to http://localhost:8000
cd frontend && npm run build                               # frontend production build
node --test src/utils/response.test.mjs src/utils/labelPrinting.test.mjs src/pages/SiteDetail.test.mjs src/utils/sms.test.mjs src/utils/leave.test.mjs  # focused frontend checks
docker compose -f docker-compose.test.yml down             # wipe the test DB
```
- Only the test files above run without a live server (`test_allocations_db.py`, `test_employee_status_history.py`, `test_site_manager_scope.py`, `test_asset_units_db.py`, `test_asset_units_issue_db.py`, `test_asset_unit_reports_db.py` and `test_sms_db.py` need the Docker DB and skip otherwise; the SMS tests never call Beem (MockTransport/dry-run); the three `test_asset_unit*_db.py` files commit rows for throwaway orgs and delete them themselves; `test_employee_asset_report.py` runs the report endpoint against SQLite stubs and needs `httpx`). Other `backend/tests/*.py` are live-server tests (`REACT_APP_BACKEND_URL`)
  that assume pre-existing data: on an empty seeded DB 68 pass / 11 fail / 34 error (KI-43). `test_assets.py` is dead.
- Never use root `docker-compose.yml` (it loads `backend/.env` = production).
- Not verified: Docker image builds, the deploy pipeline/scripts (YAML and PowerShell parse only), `gcloud` rollback, GitHub Actions.

## Conventions that differ from defaults
- Backend routers hold everything (inline Pydantic schemas, no service layer). Every query filters `org_id` from the
  JWT; zone managers are scoped with `get_zone_ids_for_user` (`None` = full access). Details: `docs/AGENT_QUICKSTART.md`.
- Routes have no trailing slash (`redirect_slashes=False`); declare static paths before `/{id}`.
- Role names in tickets are wrong; real roles: `admin`, `director`, `hr`, `zone_manager`. Broad tier =
  `{admin, director, hr}`, top tier = `{admin, director}`. Ask if unsure.
- Sessions use `autoflush=False`: `flush()` before reading a just-added row. IDs are "max + 1" strings (KI-04).
- Enum storage is mixed (UPPERCASE names vs lowercase values): read `docs/DATABASE.md` before touching enums.
- Allocations: rows decide, not `availability_status`; `end_date` is inclusive; use `local_today()` and the helpers in `services/leave_service.py`
  (`allocation_conflicts`, `close_allocation`, `sync_current_sites`). Future-dated rows apply on their date.
- "Still issued" = `quantity_returned < quantity_issued`, never `return_status`.
- Inventory items are `tracking_mode` `bulk` (counts, default) or `individual` (rows in `asset_units`, codes `SHORT-REGION-0001`).
  Count flows (receive/issue/return/write-off/adjust) return 409 for individual items (`utils/asset_units.ensure_count_based`).
  Unit serials come only from the atomic `asset_unit_counters` upsert, never max+1. Units are issued/returned by code (`POST /asset-units/issue|return`,
  helpers in `utils/asset_unit_ops.py`, row-locked, all-or-nothing, client-local dates); item counts for individual items are derived from unit statuses;
  abscond/recover/offboard-with-units are admin/director/hr only; only `issued` units count as held for the kit. Stores/units are admin/director/hr write,
  zone_manager read-only via `stores.region_id`, site_manager denied.
- Frontend: `.js` files contain JSX; `@/` = `src/`; call the API only via `@/lib/api`; invalidate React Query keys after
  mutations (staleTime 5 min). API JSON is snake_case.
- Tanzania is UTC+3; server/dates default to UTC (KI-19).

## Never do
- Edit an existing Alembic migration (a hook blocks it). Write a new one; `docs/DATA_MODEL.md` has the rules.
- Hard-delete records with history; prefer status changes (KI-11).
- Store signed/public URLs in the DB (store GCS paths). Copy helpers that look up by id without `org_id` (KI-28).
- Print, commit or write secrets, `.env` contents, real employee data, or DB dumps. `backend/backup_db.py` contains a
  hard-coded production credential (KI-46): never run it, quote it, or copy its URL anywhere.
- Fix a bug you were not asked to fix: log it in `docs/KNOWN_ISSUES.md` instead.

## Definition of done
1. Offline tests pass; a test exists for changed business logic (add one if not; `/fix-bug` for bugs).
2. `npm run build` passes if the frontend changed.
3. Models changed => new migration, `alembic upgrade head` on the Docker DB, `downgrade -1` then `upgrade head`,
   `alembic heads` = one head. Migration must be backward compatible (rollback = old image on new schema).
4. Regression check for the data areas touched: employee, contract, allocation, inventory/issuance, payroll, invoice,
   zone scoping. Re-test as `admin` and as a `zone_manager`.
5. Docs updated in the same change: affected files in `docs/` (+ `last_updated`), new/closed KI items in
   `docs/KNOWN_ISSUES.md`, `docs/ROADMAP.md` if priorities moved, this file if a command or rule changed.
6. `/ship-check` reports PASS.

## Where things are
- `docs/AGENT_QUICKSTART.md` — read before changing code (patterns, mistakes, checklist)
- `docs/ARCHITECTURE.md` — modules and flows; `docs/CODEBASE.md` — detailed layout/stack
- `docs/DATA_MODEL.md` — invariants + migration rules; `docs/DATABASE.md` — per-table schema
- `docs/DOMAIN.md` — glossary + rules; `docs/BUSINESS_RULES.md` — module-by-module detail
- `docs/API.md` — endpoints + role matrix; `docs/FRONTEND.md` — pages/services
- `docs/DEPLOYMENT.md` — environments, release, rollback; `docs/KNOWN_ISSUES.md`; `docs/ROADMAP.md`; `docs/decisions/`
- Path-scoped rules: `.claude/rules/`. Workflows: `/plan-feature /fix-bug /db-change /ship-check /release /update-docs /next-improvement`.
- Docs say "Unverified" where inferred. Where code and docs disagree, the code wins: fix the doc.

Site-manager HTTP regression: `tests/test_site_manager_scope.py` requires the disposable Docker DB and httpx; fixtures and endpoint writes are rolled back. Latest Alembic head: `f3a6c8e1b5d9`. Site managers use `site_scope.py` plus an API permission dependency; full-access and zone-manager behavior remains inline.

Fast leave-only checks (no server or database): install test dependencies `pytest httpx aiosqlite`, set `DATABASE_URL` to the localhost test URL and run `python -m pytest tests/test_leave.py -q`. Set `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1` locally to avoid unrelated plugin startup cost.
