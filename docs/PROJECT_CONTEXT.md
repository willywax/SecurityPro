---
last_updated: 2026-11-03
snapshot_commit: f7857e6 (branch emergent)
refresh_with: /update-context
---

# SecurityPro ("Opsys"): project context handoff

## 1. How to use this file

This is a standalone briefing on the SecurityPro codebase for an AI assistant that has **no access to the repo**. Use it to
understand the project and to write accurate prompts for **Claude Code**, which does have the repo and runs the commands below.
If you need the contents of a file, an endpoint's exact behaviour or a schema detail that is not here, **ask the user to paste
it or ask Claude Code to read it. Do not guess.** Items marked "Unverified" are inferred, not confirmed.

## 2. Snapshot

| Item | Value |
|---|---|
| Name | SecurityPro, branded "Opsys" (repo folder `SRCOps/SecurityPro`) |
| Purpose | Multi-tenant back-office SaaS for Tanzanian security-guard companies |
| Covers | employees, contracts, zones/regions/sites/clients, guard allocations, daily logs, events, inventory and guard kit, payroll, invoices |
| Users | Staff of each security company: admin, director, hr, zone_manager, site_manager (section 5) |
| Status | In production on Google Cloud Run + Neon Postgres. Deployed manually by the owner. |
| Default branch | `emergent` (also current). `main` is stale (19+ commits behind). |
| Snapshot commit | `f7857e6` "feat: site manager role, events, employee status history; refresh docs" (2026-11-03) |
| Git state at snapshot | Local `emergent` is 24 commits ahead of `origin/emergent`: **not pushed yet**. Production migration `b8d2f0a4c6e1` **not run** on Neon. |
| Alembic head | `d5b8e1f3a7c4` (26 migration files, single linear chain; `c9e1a3b5d7f2` (individual asset tracking Phase 1) and `d5b8e1f3a7c4` (Phase 2) are local only, not run on Neon) |
| Size | About 39 tables, 24 routers in `backend/routers/`, 39 page components in `frontend/src/pages/`. Endpoint count (about 151 before site-manager/events work) is Unverified now. |
| Language of UI | English. No Swahili strings were found in the code. |

## 3. Tech stack

| Layer | Technology (from `requirements.txt`, `package.json`, Dockerfiles, CI) |
|---|---|
| Backend | Python 3.11 in Docker/CI (local dev venv is 3.13), FastAPI 0.110.1, uvicorn 0.25.0, Pydantic v2 (>=2.6.4) |
| ORM / migrations | SQLAlchemy 2 **async** (`AsyncSession`, asyncpg >=0.29), Alembic >=1.13 (hand-written migrations) |
| Auth libs | PyJWT, python-jose, passlib, bcrypt 4.1.3 |
| Database | PostgreSQL. Production: Neon. Local/CI: Docker `postgres:16-alpine` on port 5433 |
| File storage | Google Cloud Storage via `google-cloud-storage` (`backend/services/storage_service.py`) |
| Frontend | React 19, Vite 6, React Router 7, TanStack React Query 5, axios, Tailwind 3, shadcn/ui, sonner toasts. Docker build uses Node 18, CI uses Node 20 (local machine runs a newer Node). |
| Hosting | Google Cloud Run (backend port 8080, frontend nginx port 80), region us-central1, plus a GCS bucket. Details: `docs/DEPLOYMENT.md`. |
| CI | `.github/workflows/ci.yml`: offline tests, migration chain and frontend build on PRs. **Unverified until it has run on GitHub.** Never deploys. |
| Dead/legacy | MongoDB-era leftovers, CRA/craco leftovers, `backend/routers/assets.py` (unregistered). See `docs/KNOWN_ISSUES.md` "Dead code". |

## 4. Repo structure

```
SecurityPro/
├── CLAUDE.md                  # project instructions Claude Code reads every session (authoritative rules)
├── .claude/
│   ├── settings.json          # permission allow/deny lists + PreToolUse hook
│   ├── hooks/guard.py         # blocks prod-DB-reaching commands, .env edits, edits to committed migrations
│   ├── rules/                 # path-scoped rules: backend-api.md, backend-db.md, frontend.md, tests.md
│   ├── skills/<name>/SKILL.md # slash commands (section 9)
│   └── agents/code-reviewer.md
├── docs/                      # full reference docs (list in section 9); decisions/ holds 7 ADRs
├── backend/
│   ├── server.py              # FastAPI app, router registration, startup seed + contract-expiry check
│   ├── seed.py                # runs on EVERY startup; seeds demo org/admin/system roles
│   ├── routers/               # ALL logic: inline Pydantic schemas + rules + queries (no service layer)
│   │   └── allocations, asset_types, auth, clients, contracts, daily_logs, dashboard, employees (largest),
│   │       events, files, guard_kit, inventory, invoices, issuances, notifications, payrolls, regions,
│   │       reports, sites, store, users, write_offs, zones   (assets.py is dead/unregistered)
│   ├── models/                # SQLAlchemy models; base.py gives id, org_id, created_at, updated_at, created_by;
│   │                          # enums.py holds enums; models are imported in db/base.py for Alembic
│   ├── middleware/            # zone_scope.py (zone managers), site_scope.py (site managers),
│   │                          # permissions.py (deny-by-default API dependency for site_manager)
│   ├── services/              # storage_service.py (GCS), employee_status.py (status history)
│   ├── utils/auth.py          # JWT creation/decoding, get_token_data dependency
│   ├── db/                    # session.py (async engine, loads backend/.env!), dependencies.py (get_db), base.py
│   ├── alembic/versions/      # migrations; env.py also loads backend/.env
│   ├── tests/                 # 7 offline/local test files (incl. test_asset_unit_rules, test_asset_units_db) + live-server integration tests
│   ├── Dockerfile, cloudbuild.yaml, requirements.txt, requirements-prod.txt
│   └── (legacy scripts: create_*.py, check_*.py, verify_*.py, full_reset_db.py: do not run)
├── frontend/
│   ├── src/App.js             # routes
│   ├── src/pages/             # one file per screen (*.js contains JSX)
│   ├── src/services/          # <name>Service.js: the only place API calls live (via src/lib/api.js)
│   ├── src/components/        # layout/Sidebar.js, PermissionGate.jsx, ProtectedRoute.js, ui/ (shadcn, generated)
│   ├── src/hooks/             # usePermission.js, useZoneScope.js, useFilterState.js
│   ├── src/constants/userRoles.js, src/context/AuthContext.js, src/lib/{api,queryClient}.js
│   └── Dockerfile, nginx.conf, cloudbuild*.yaml, vite.config.js
├── docker-compose.test.yml    # disposable test DB (USE THIS)
├── docker-compose.yml         # root compose: loads the PRODUCTION env file: do not use
├── deploy.sh, deploy.ps1, quick-update.ps1, DEPLOYMENT_GUIDE.md   # manual deploy path (human only)
└── .github/workflows/         # ci.yml (checks), deploy.yml (stale, manual-trigger only)
```

Left out above: `node_modules/`, `venv/`, `dist/`, `__pycache__/`, tracked Mongo-era files (`backend/MIGRATION_*.md`, `test_result.md`, `memory/`).

## 5. Architecture

**Request flow.** Browser (React SPA) → `pages` → `services/*Service.js` → `lib/api.js` (axios, JWT) → `/api/...` on FastAPI →
router handler. Dependencies: `get_token_data` (JWT claims `sub`, `org_id`, `role`), `get_db` (async session, commits per
request), then a role/zone/site filter. No background jobs. Contract expiry runs only at process start and via
`POST /api/contracts/run-expiry-check`.

**Main modules** (backend router ↔ frontend page): auth/users (`auth.py`, `users.py`, `UsersPage.js`); employees
(`employees.py`, `EmployeeList/Detail/Create.js`); contracts (`contracts.py`); zones and regions; clients and sites (site
deactivation needs approval and sends notifications); allocations (guard ↔ site, transfers); daily logs (two shifts per site
per day, attendance, incidents); events (`events.py`, `EventsPage.js`); inventory, issuances, guard kit, store, write-offs;
payroll; invoices (payments backend-only); reports; dashboard; notifications; files (GCS).

**Integrations.** Only GCS. No email, SMS or payment provider (forgot-password is a placeholder).

**Auth.** Email + password login, JWT access token (HS256, 30 minutes), refresh token endpoint exists but the frontend has no
refresh flow (a 401 logs the user out). Any 401 → logout. Role changes only apply after the token expires.

**Roles.** The ticket/spec wording often differs from the code. Real roles are exactly:
`admin`, `director`, `hr`, `zone_manager`, `site_manager`.
- Broad tier = `{admin, director, hr}`; top tier = `{admin, director}` (user management, site-assignment, deactivation approval).
- Mapping used so far: "hr_admin / super_admin / md / general_manager" → broad tier; "super_admin / md" → top tier. Confirm with the
  user when unsure.
- `zone_manager`: sees only zones in `user_zone_assignments`; enforced per query with `get_zone_ids_for_user`
  (`None` = full access, `[]` = nothing).
- `site_manager` (new 2026-11-03): sees only sites in active `user_site_assignments`; enforced by `get_site_ids_for_user`
  (`middleware/site_scope.py`) in list queries **and** by the deny-by-default dependency `middleware/permissions.py`. Read-only except
  submitting daily logs and creating events. Never sees former employees. Allocation writes → 403. Payroll, invoices,
  payments, settings, reports → 403. Frontend shows sidebar: My Sites, My Site Staff, Daily Logs, Events.
- Authorization for older roles is **inline and sparse** (many write endpoints have no role check). Frontend gating is cosmetic;
  the backend is the authority. See `docs/API.md` role matrix.
- "Zone manager" has two meanings: the user role vs an employee whose job title is Zone Manager (display only).

**Tenancy.** Every row has `org_id`; every query must filter it from the JWT. No FK or RLS enforces this.

## 6. Data model

Per-table detail: `docs/DATABASE.md`. Invariants: `docs/DATA_MODEL.md`.

**Key entities and relationships**
- `organizations` (tenant) → `users` (+ `user_zone_assignments`, `user_site_assignments`), `roles` (system roles seeded per org).
- `zones` → `regions` → `sites` and `employees` (zone is derived via `region_id`; NULL region = outside every zone).
- `clients` → `sites` → `events`, `daily_logs` (→ attendance, incidents).
- `employees` → `employee_contracts`, `employment_periods`, `employee_status_history`, `employee_site_allocations`,
  `inventory_issuances`, `payrolls`, bank/referee/next-of-kin/documents.
- `stores` → `inventory_items` → `inventory_transactions`; `guard_kit_items`; `invoices` → `invoice_sites`/`invoice_items`; payments.

**Rules that must always hold** (enforced in code, almost none by DB constraint, so bugs corrupt silently)
1. Every query filters `org_id`.
2. One active contract per employee. One active allocation per guard.
3. `employees.availability_status` and `current_site_id` mirror the active allocation. Allocate, transfer, deallocate, site
   deactivation and offboarding must keep them in sync.
4. Employee status follows contract/offboarding: contract expiry → `inactive`; terminate → `terminated`; create/renew →
   `active`; rehire → `rehired`. Only `active`/`rehired` count as current employees.
5. Stock: `available = current_count - issued_count`; issue ≤ available; return ≤ outstanding; every movement writes an
   `inventory_transactions` row. "Still issued" means `quantity_returned < quantity_issued`, **never** `return_status`.
6. Files: store GCS object **paths**, never signed or public URLs.
7. IDs (`EMP0001`, `CON0001`, ...) are "max + 1" strings with no unique constraint. Call `flush()` before generating the next
   in the same transaction (sessions use `autoflush=False`).
8. Money is `Float` TZS; invoice dates are strings (known debt).
9. Enum storage is mixed (UPPERCASE member names vs lowercase values). Read `docs/DATABASE.md` before touching enums.
   Prefer `String` status columns with a comment listing the values.
10. Migrations must be backward compatible (see section 12).

## 7. Business rules and glossary

No Swahili terms appear in the code or docs; the context is Tanzanian (TZS, NIN, UTC+3). Unverified: local terminology the
owner uses outside the code.

| Term | Meaning |
|---|---|
| Organization / org | Tenant: one security company |
| Guard / Staff | `employees.employee_type`: `guard` (deployable to sites) or `staff` (office, never allocatable) |
| Zone → Region → Site | Geography hierarchy; zone managers see assigned zones only |
| Client / Site | Customer account / guarded location belonging to a client. Site status: active, inactive, under_review |
| Allocation / Transfer | Guard placed at a site (dated) / moved between sites (audit row `guard_transfers`) |
| Contract | Fixed term of **3 or 6 months**, one active per employee; extension 1–24 months; renew from non-active |
| Employment period | One stint of employment; rehire starts a new period |
| Offboarding / Rehire | Departure with reason (resigned, terminated, contract_expired, absconded, other) / return of a former employee |
| Former employee | resigned, terminated, absconded, inactive. Hidden from lists; visible to admin/director/hr only |
| Absconded | Left without returning assets; outstanding assets are written off automatically |
| Store / Item / Asset type | One central store per org; stock items; item categories |
| Issuance / Return / Write-off | Assets given out / returned / removed from stock (damaged, lost, expired, obsolete, absconded) |
| Guard kit | Org-wide standard item list each guard should hold (required vs optional); drives kit score |
| Profile completion | 8 sections × 12.5 % (basic, photo, bank, referee, next of kin, contract, assets, documents) |
| Daily log | One two-shift (morning/evening) attendance + incident record per site per day |
| Event | A dated site occurrence (title, description, date, status open) created per site |
| NIN | Tanzanian national ID, exactly 20 digits. Phone regex `^(\+255|0)[67]\d{8}$` |
| TZS | Currency; no VAT/tax model |

Other rules: contract create expires the previous active one; terminate needs a reason of at least 20 characters; active
contracts may only patch salary/notes. Allocation is refused to inactive sites; zone managers need the site's zone (both
zones for a transfer). Only active/rehired employees can be issued assets or offboarded. Payroll prefills salary from the
active contract. Payroll/invoice status changes are UI-enforced only. **Not implemented (do not assume):** region matching on
allocation, approval workflows other than site deactivation, scheduled contract expiry.
Full detail: `docs/BUSINESS_RULES.md` and `docs/DOMAIN.md`.

## 8. Commands

Run from the repo root in **Git Bash** on Windows. **Always** export the test DB URL in every shell first: the file
`backend/.env` is the PRODUCTION database and is loaded implicitly by `db/session.py` and `alembic/env.py`.

| Purpose | Command | Status |
|---|---|---|
| Start test DB | `docker compose -f docker-compose.test.yml up -d --wait` | verified |
| Point at test DB | `export DATABASE_URL="postgresql+asyncpg://test:test@localhost:5433/securitypro_test"` | verified |
| Install backend | `cd backend && pip install -r requirements.txt` (venv at `backend/venv`) | not verified (a clean install was never completed; CI install also unverified) |
| Install frontend | `cd frontend && npm install` | not verified |
| Migrate | `cd backend && venv/Scripts/alembic.exe upgrade head` | verified (full chain builds from scratch) |
| Check single head | `venv/Scripts/alembic.exe heads` (must print only `d5b8e1f3a7c4`) | verified |
| Roll back one | `venv/Scripts/alembic.exe downgrade -1` then `upgrade head` | verified for the latest migration only |
| Offline tests | `venv/Scripts/python.exe -m pytest tests/test_daily_logs_two_shift.py tests/test_daily_logs_list.py tests/test_issuance_filters.py tests/test_employee_status_history.py tests/test_site_manager_scope.py tests/test_asset_unit_rules.py tests/test_asset_units_db.py -q` | verified: 66 passed, 1 skipped (opt-in test) on 2026-11-06 |
| Run backend | `venv/Scripts/python.exe -m uvicorn server:app --port 8000 --reload` (startup seeds the test DB) | verified |
| Run frontend | `cd frontend && npm run dev` (Vite on :5173, API at `VITE_API_URL`, default http://localhost:8000) | verified |
| Build frontend | `cd frontend && npm run build` (the only frontend check; there is no lint and no frontend tests) | verified |
| Wipe test DB | `docker compose -f docker-compose.test.yml down` | verified |
| Deploy | `./deploy.sh` or `.\quick-update.ps1` (human only; Claude never runs them) | not verified |
| Production migrate | human runs `alembic upgrade head` with `backend/.env`; **deploy scripts do not run migrations** | not verified |
| Rollback | shift Cloud Run traffic to the previous revision (DB is not rolled back) | not verified |

Notes: other `backend/tests/*.py` files are live-server tests (`REACT_APP_BACKEND_URL`) that assume pre-existing data; on an
empty seeded DB 68 pass, 11 fail, 34 error (KI-43). `test_assets.py` is dead. `test_site_manager_scope.py` and
`test_employee_status_history.py` need the Docker DB. A `PreToolUse` hook blocks any command touching the DB unless
`DATABASE_URL` points at localhost.
Env variable **names**: backend `DATABASE_URL`, `JWT_SECRET_KEY`, `CORS_ORIGINS`, `GCS_BUCKET_NAME`,
`GOOGLE_APPLICATION_CREDENTIALS`, `MEDIA_CDN_BASE_URL`, `PORT`; frontend `VITE_API_URL`; tests `REACT_APP_BACKEND_URL`,
`DAILY_LOGS_DB_TEST`. Values live outside the repo and must never be written into files or prompts.

## 9. Claude Code workflow

Claude Code reads `CLAUDE.md` every session. Its rules override defaults. Slash commands are skills in `.claude/skills/`.

| Command | Use it when |
|---|---|
| `/plan-feature <feature>` | **Start here for any new feature or non-trivial change.** Clarifies requirements, explores code, writes a plan and waits for approval before coding |
| `/fix-bug <bug or KI-xx>` | A bug: reproduce, failing test first, fix the cause, verify, update KNOWN_ISSUES |
| `/db-change <schema change>` | Any model/schema change: backward-compatible hand-written migration verified up, down, up on the Docker DB. Manual-only |
| `/ship-check` | Before committing/merging: runs migrations, tests, build, diff review, regression and docs check; reports PASS or FAIL |
| `/update-docs [git range]` | Bring `docs/`, `CLAUDE.md`, rules and skills back in line with recent code changes |
| `/update-context` | Refresh this file (`docs/PROJECT_CONTEXT.md`) from the current repo. Manual-only |
| `/release` | Prepare a production release: gives the human exact migration, deploy, smoke-test and rollback steps. Claude never deploys. Manual-only |
| `/next-improvement` | Take the top open item in `docs/ROADMAP.md` and start `/plan-feature` on it |
| `/code-review`, `/security-review`, `/simplify`, `/init` | Built-in Claude Code commands, available in addition |

**Subagent:** `code-reviewer` (`.claude/agents/code-reviewer.md`): read-only diff reviewer (Read, Grep, Glob, limited git commands).
Checks a change against CLAUDE.md, `.claude/rules/`, `docs/DOMAIN.md`, `docs/DATA_MODEL.md`. Used from `/ship-check`.

**Hook:** `.claude/hooks/guard.py` (PreToolUse on Bash/Edit/Write) blocks: DB-touching commands without a localhost
`DATABASE_URL`; edits to `.env` or the GCS key file; edits to already-committed Alembic migrations.
`.claude/settings.json` also denies `gcloud`, `git push`, `git reset --hard`, `git clean`, `rm -rf`, the deploy scripts and reading
env/key files.

**Path-scoped rules** (`.claude/rules/`): `backend-api.md` (org_id, scoping, role checks, async, errors), `backend-db.md`
(migrations, expand/contract, enums), `frontend.md` (API via services, React Query invalidation, v5 API), `tests.md`.

**Docs to read** (all under `docs/`): `AGENT_QUICKSTART.md` (patterns and mistakes: read first), `ARCHITECTURE.md`, `CODEBASE.md`,
`DATA_MODEL.md`, `DATABASE.md`, `DOMAIN.md`, `BUSINESS_RULES.md`, `API.md`, `FRONTEND.md`, `DEPLOYMENT.md`,
`KNOWN_ISSUES.md`, `ROADMAP.md`, `decisions/` (7 ADRs), `README.md` (index).

**Definition of done** (from `CLAUDE.md`):
1. Offline tests pass, and a test exists for changed business logic.
2. `npm run build` passes if the frontend changed.
3. Models changed → new migration; `upgrade head`, `downgrade -1`, `upgrade head` on the Docker DB; `alembic heads` shows one head;
   migration is backward compatible.
4. Regression check for the data areas touched (employee, contract, allocation, inventory/issuance, payroll, invoice, zone
   scoping), re-tested as `admin` and as a `zone_manager` (plus `site_manager` if site scope is involved).
5. Docs updated in the same change (affected `docs/` files and `last_updated`, KNOWN_ISSUES, ROADMAP, CLAUDE.md if a command or
   rule changed).
6. `/ship-check` reports PASS.

## 10. Current work

**Recently done (2026-11-03, commit `f7857e6`, all in one commit on `emergent`, not pushed):**
- **Site manager role**: `user_site_assignments` table, role `site_manager`, scoping helper `middleware/site_scope.py`,
  deny-by-default dependency `middleware/permissions.py`, assignment endpoints `GET/PATCH /api/settings/users/{id}/sites`,
  frontend `isSiteManager` helper, restricted sidebar/pages, "Assign Sites" on the Users page. Migration `b8d2f0a4c6e1`.
  Regression test `backend/tests/test_site_manager_scope.py` covers the 10 spec scenarios (verified on the Docker DB).
- **Events module**: `models/event.py`, `routers/events.py`, `EventsPage.js`, `eventService.js` (list/detail/create, scoped).
- **Employee status history**: `models/employee.py` (`EmployeeStatusHistory`), `services/employee_status.py`, migration
  `a7c1e9d3b5f2` (with backfill), `EmploymentTimeline.jsx`, test `test_employee_status_history.py`.
- **Tooling/docs setup**: `CLAUDE.md`, `.claude/`, the `docs/` set, Docker test DB, CI workflow, neutralised stale deploy workflow.
- Docs and head ids refreshed on 2026-11-03 to match the code.

**In progress / pending (owner actions):**
- Push `emergent` to GitHub (the owner does this; Claude may not).
- Run migrations `a7c1e9d3b5f2` (status history; per docs verified applied earlier) and `b8d2f0a4c6e1` on Neon **before** deploying code,
  with a Neon restore point first (how the team backs up is Unverified).
- `/ship-check` was **not run** on this commit. The UI was not clicked through in a browser for the site-manager flows.
- Secret rotation tasks recorded in KNOWN_ISSUES (owner-only).

**Known issues:** `docs/KNOWN_ISSUES.md` holds KI-01 to KI-47. Summary by group (read the file for details):
- Bugs KI-01 to KI-19: invoices payments route order, payroll/ID generators, legacy contract endpoints, asset return status
  sync, allocation filters, hard deletes, auth quirks, UTC date defaults.
- Security/authorization KI-20 to KI-29 and KI-46: authorization gaps on older roles and secret-handling issues. **Details
  deliberately not repeated here.**
- Incomplete features KI-30 to KI-38: payments UI, approval workflows, scheduler, general permissions, store creation.
- Deploy/test gaps KI-39 to KI-47: no migration step in deploy scripts, env-var handling in deploy scripts, integration-test data
  assumptions, runtime version mismatch, status-history caveats.

## 11. Roadmap

From `docs/ROADMAP.md`. **Provisional**: the owner has not confirmed priorities. Sizes: S = hours, M = days, L = a week or more.

| # | Priority | Item | Size |
|---|---|---|---|
| 1 | P0 | Make deploys safe: migration step in the release process, stop deploys wiping service config, delete the dead workflow | S |
| 2 | P0 | Close unauthenticated/debug endpoints and harden auth startup (see KI-22 to KI-25) | S |
| 3 | P0 | Shared role-check dependency on all write endpoints; scope detail endpoints | M |
| 4 | P0 | Test safety net: seed fixtures for the Docker DB so the integration suite runs; add `httpx`; run in CI | M |
| 5 | P1 | Bulk payroll duplicate `payroll_id` | S |
| 6 | P1 | Exclude former employees from allocation lists and allocate | S |
| 7 | P1 | Unique-safe ID generation (sequences or constraints + retry) | M |
| 8 | P1 | Create an employment period when an employee is created | S |
| 9 | P1 | Retire legacy contract endpoints that bypass the lifecycle | S |
| 10 | P1 | Single "outstanding" definition for issuances; sync `return_status` | M |
| 11 | P1 | Status/soft-delete instead of hard delete for employees, sites, clients | M |
| 12 | P1 | Scheduled contract expiry (Cloud Scheduler) | M |
| 13 | P2 | Money to `Numeric`, invoice dates to `date`, enforce payroll/invoice status transitions | M |
| 14 | P2 | N+1 queries, unpaginated endpoints, missing indexes | M |
| 15 | P2 | Token refresh flow, case-insensitive login, password policy | M |
| 16 | P2 | Frontend lint, tests, error boundary, code-splitting (bundle is about 1 MB) | M |
| 17 | P2 | Remove dead code and stale Mongo-era files | S |
| 18 | P2 | Payments UI, approval workflows, finish events (dashboard counters, edit/close) | L |

## 12. Constraints

**Must never break:** employee data with contracts, assets (issuances/kit), allocations, zones, payroll, invoices. Re-test as
`admin` and `zone_manager` (and `site_manager` where relevant) after any change touching them.

**Never do, or only with explicit owner approval:**
- Touch the production database. `backend/.env` is production; every DB-touching command needs a localhost `DATABASE_URL`
  (the hook enforces this for Claude). Use only the Docker test DB.
- Run `gcloud`, `deploy.*`, `quick-update.ps1`, or `git push`. The human deploys, pushes and runs production migrations.
- Read, print, commit or write secrets, `.env` contents, the GCS key file, real employee data or DB dumps. Do not run
  `backend/backup_db.py` (see KI-46).
- Edit an existing Alembic migration. Write a new one. Migrations must be **backward compatible** (expand/contract) because rollback
  means an older Cloud Run image running against the already-migrated DB: additive changes only; no drop/rename in the same release;
  no NOT NULL without default/backfill.
- Hard-delete records with history; prefer status changes (KI-11).
- Store signed or public URLs in the DB (store GCS paths). Copy helpers that look up by id without `org_id` (KI-28).
- Fix a bug you were not asked to fix; log it in `docs/KNOWN_ISSUES.md` instead.
- Use root `docker-compose.yml`, add trailing slashes to API routes (`redirect_slashes=False`), or declare `/{id}` routes before
  static sibling paths.
- Change a response shape without updating `docs/API.md` and the matching `frontend/src/services/*Service.js`.
- Use autogenerate for Alembic (it would propose dropping `notifications` and `uq_guard_kit_items_org_item`).

**Code conventions that differ from defaults:** routers hold everything (no service layer); every query filters `org_id`;
sessions use `autoflush=False` (flush before reading a just-added row); frontend `.js` files contain JSX; `@/` = `src/`;
call the API only via `@/lib/api`; invalidate React Query keys after mutations (global staleTime 5 minutes); API JSON is
snake_case; Tanzania is UTC+3 but server and date defaults are UTC (KI-19).

## 13. How to write prompts for this repo

1. **Pick the slash command first.** New feature or change → `/plan-feature`. Bug → `/fix-bug`. Schema change → `/db-change`.
   Finish → `/ship-check`. Docs drift → `/update-docs`. Release → `/release` (prepare only).
2. **Use real role names:** `admin`, `director`, `hr`, `zone_manager`, `site_manager`; say "broad tier" or "top tier" if you mean the
   groups. Do not use "super admin", "MD", "HR admin", etc.
3. **Name the files.** Claude Code should read `docs/AGENT_QUICKSTART.md` first, then the specific router
   (`backend/routers/<module>.py`), model (`backend/models/<module>.py`), service (`frontend/src/services/<module>Service.js`) and
   page(s) (`frontend/src/pages/*.js`), plus the matching sections of `docs/BUSINESS_RULES.md`, `docs/DATABASE.md`, `docs/API.md`.
   Scoping examples: `backend/middleware/zone_scope.py`, `site_scope.py`, `permissions.py`.
4. **State who sees what** (which roles, scoped to zone/site or not) and which data areas must not regress.
5. **Require the checks:** work only against the Docker DB; add or update a test for changed business logic; `npm run build` if the
   frontend changed; new migration + `upgrade`/`downgrade -1`/`upgrade` + one head if models changed; re-test as `admin` and
   `zone_manager`; update `docs/` in the same change; end with `/ship-check`. Say what is out of scope.
6. **Tell it not to push, deploy or touch production**, and to log unrelated bugs in KNOWN_ISSUES rather than fix them.
7. Ask Claude Code for facts you lack ("show me the response shape of `GET /api/sites`") instead of assuming.

**Example prompt (to give Claude Code):**

```
/plan-feature Let hr users export the active employees of a site as CSV from the Site detail page.

Read docs/AGENT_QUICKSTART.md, then docs/BUSINESS_RULES.md (employees, zone scoping), backend/routers/employees.py,
backend/middleware/zone_scope.py, frontend/src/pages/SiteDetail.js and frontend/src/services/employeeService.js.

Who: admin, director, hr only. zone_manager and site_manager must get 403 and see no button.
Scope: only employment_status in (active, rehired) at that site, filtered by org_id. No salary or bank fields.
Do not break employee, allocation or zone scoping. Add an offline-friendly test for the filter, run npm run build,
re-test as admin and zone_manager, update docs/API.md and docs/FRONTEND.md, and finish with /ship-check.
Use the Docker test DB only. Do not push, deploy or run production migrations. Log any unrelated bug in docs/KNOWN_ISSUES.md.
Show me the plan and wait for approval before coding.
```

## 14. Open questions / Unverified

- Owner priorities: the roadmap is derived from code analysis, not confirmed.
- CI workflow (`.github/workflows/ci.yml`) has never run on GitHub; a clean `pip install` of the requirements was never completed.
- Which deploy path is actually used (scripts vs the stale GitHub workflow) was inferred from git history.
- Production Cloud Run configuration (env vars, CORS, scaling), Neon plan/backup/restore method, monitoring and alerting.
- Whether migrations `a7c1e9d3b5f2` and `b8d2f0a4c6e1` have been applied to production (docs say `b8d2f0a4c6e1` has not).
- Older migration downgrades (only the latest was tested).
- Current endpoint count and exact table count after the site-manager/events work (about 39 tables; endpoints unverified).
- Real-world meaning of statuses such as site `under_review` and client `prospect`; the business's payroll calendar.
- Site-manager UI flows were verified by build and backend HTTP tests, not by clicking through in a browser.
- `docs/KNOWN_ISSUES.md` and some docs carry older "last verified" dates (2026-09-29) for sections not touched since.
- Swahili/local terms used by the owner's staff: none are in the code; unknown.


## Manual unit-code entry decision (2026-11-06)

Unit codes are typed by hand. Scanning is cancelled and Phase 4 is **not planned**; do not build a scanning feature or “Verify kit” scan workflow. Labels are text-only: large bold monospace unit code, truncated item name and size below. QR generation and the qrcode dependency have been removed from source, package.json and the lockfile. Keep the configurable A4 layout, saved settings, SAMPLE calibration page and visible 500-label truncation warning that blocks partial printing. Browser click-through and real A4 printing remain unverified (KI-61/KI-62).
