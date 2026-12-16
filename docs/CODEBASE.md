---
last_updated: 2026-12-16
generated_by: codebase analysis
status: auto-generated — keep in sync when making changes
---

# SecurityPro Codebase Reference

## Project Overview

SecurityPro (branded in the UI as **"Opsys"** / **"Lakezone Operation System"**) is a multi-tenant
SaaS back-office for security-guard companies operating in Tanzania. It manages:

- **HR**: employees (guards), bank accounts, referees, next of kin, documents (GCS), employment
  history, employment periods (turnover / rehire), offboarding, profile-completion scoring.
- **Contracts**: fixed-term (3 or 6 month) employment contracts with renew / extend / terminate /
  auto-expire.
- **Geography & access scoping**: Zones → Regions → Sites. Zone-manager users are scoped to their
  assigned zones.
- **Clients & Sites**: client accounts, sites, a site-deactivation approval workflow.
- **Allocations**: assigning guards to sites, transfers, allocation history.
- **Daily Logs**: one two-shift (morning/evening) attendance + incident log per site per day.
- **Inventory / Assets**: a single central store, asset types, inventory items, issuance to
  employees/sites, returns, write-offs, a "guard kit" definition.
- **Payroll**: per-employee monthly payroll records (single + bulk), salary pulled from the active
  contract.
- **Invoices & Payments**: client invoices grouped by site with line items; payments with
  allocations (backend only — no payments UI).
- **Reports**: filterable employee report with CSV export; contract-expiry counts.
- **Notifications**: in-app notifications (currently only used by the site-deactivation workflow).
- **Users**: user accounts, roles, zone assignments.

Locale specifics baked into the code: Tanzanian phone validation `^(\+255|0)[67]\d{8}$`,
20-digit NIN (National ID) validation, currency formatted as `TZS` (`frontend/src/utils/currency.js`).

The project was bootstrapped on emergent.sh (see `.emergent/`, `@emergentbase/visual-edits`
devDependency, `emergentintegrations` in `requirements.txt`) and originally used MongoDB; it was
migrated to PostgreSQL + SQLAlchemy async. Remnants of the Mongo era still exist
(`backend/models/__init__.py`, `README.md`) — see [KNOWN_ISSUES.md](KNOWN_ISSUES.md).

### Tech stack (summary)

| Layer | Technology |
|---|---|
| Backend | Python 3.11, FastAPI 0.110.1, Uvicorn 0.25.0, SQLAlchemy 2.x async + asyncpg |
| DB | PostgreSQL (production: Neon, `sslmode=require`), Alembic migrations |
| Auth | JWT HS256 via `python-jose`, bcrypt via `passlib` |
| Files | Google Cloud Storage (signed URLs), optional CDN base URL |
| Frontend | React 19, Vite 6, React Router 7, TanStack React Query 5, axios, Tailwind 3, shadcn/ui (Radix), sonner toasts, lucide-react icons |
| Hosting | Google Cloud Run (backend + nginx-served frontend), images built with Cloud Build |

## Architecture

```
 ┌──────────────────────────────────────────────────────────────────────────┐
 │  Browser — React SPA (Vite build, served by nginx on Cloud Run)          │
 │                                                                          │
 │  pages/*  ──►  services/*Service.js  ──►  lib/api.js (axios instance)    │
 │     ▲              (one per module)        baseURL = VITE_API_URL + /api │
 │     │                                      Authorization: Bearer <jwt>   │
 │  React Query cache (lib/queryClient.js)    401 → clear tokens → /login   │
 │  AuthContext (user, organization, login/logout)                          │
 │  useFilterState (filters in URL query string)                            │
 └───────────────────────────────┬──────────────────────────────────────────┘
                                 │ HTTPS JSON (+ multipart for uploads)
                                 ▼
 ┌──────────────────────────────────────────────────────────────────────────┐
 │  FastAPI app — backend/server.py (Cloud Run, 1 uvicorn worker)           │
 │                                                                          │
 │  CORSMiddleware (CORS_ORIGINS)                                           │
 │  /uploads  → StaticFiles (legacy local photos)                           │
 │  /api      → api_router                                                  │
 │     ├─ /health, /, /organization (inline in server.py)                   │
 │     └─ 22 routers in backend/routers/*.py                                │
 │           │  Depends(get_token_data)  → JWT claims {sub, email,          │
 │           │                             org_id, role}                    │
 │           │  Depends(get_db)          → AsyncSession (commit/rollback)   │
 │           │  get_zone_ids_for_user()  → zone scoping for zone_manager    │
 │           ▼                                                              │
 │     SQLAlchemy models (backend/models/*.py) — every row has org_id       │
 │                                                                          │
 │  lifespan startup: seed_database() + run_contract_expiry_check()         │
 └───────────┬──────────────────────────────────────────┬───────────────────┘
             │ asyncpg (pool 5 + overflow 10,           │ google-cloud-storage
             │ pre_ping, recycle 300s, ssl=require)     │ (key file / JSON env / ADC)
             ▼                                          ▼
 ┌────────────────────────────┐          ┌────────────────────────────────────┐
 │ PostgreSQL (Neon)          │          │ GCS bucket (GCS_BUCKET_NAME)       │
 │ 39 tables, Alembic head    │          │  employees/photos/<emp_id>/<uuid>  │
 │ head d5b8e1f3a7c4          │          │  employees/documents/<emp_id>/...  │
 └────────────────────────────┘          │ Signed URLs (60 min) or CDN URL    │
                                         └────────────────────────────────────┘
```

Key architectural decisions (as implemented):

- **Multi-tenancy by column**: every table inherits `org_id` from `models.base.BaseModel`. There is
  **no FK** from `org_id` to `organizations` and **no row-level security** — isolation relies on every
  query adding `Model.org_id == org_id` taken from the JWT.
- **Authorization lives inside route handlers**, not in decorators/dependencies. Role checks are
  inline (`if role not in {...}: raise HTTPException(403)`), and many endpoints have none. See
  [API.md → Role Permissions Matrix](API.md#role-permissions-matrix).
- **Zone scoping** (`backend/middleware/zone_scope.py`) is a helper function, not ASGI middleware:
  `get_zone_ids_for_user()` returns `None` for full-access roles (`admin`, `director`, `hr`) and a list
  of zone UUIDs (from `user_zone_assignments`) for anyone else.
- **Pydantic schemas are defined inline inside each router module**, not in `backend/schemas/`
  (which only holds auth schemas).
- **No service layer** for business logic — routers talk to the ORM directly. The only service is
  `services/storage_service.py` (GCS).
- **Files never stored as URLs**: GCS object paths are stored (`employees.photo_path`,
  `employee_documents.gcs_path`); signed URLs are generated per response.
- **Frontend state**: server state in React Query; list filters in the URL (`useFilterState`);
  auth in `AuthContext`; everything else is local component state. No Redux/Zustand.

### Repository layout

```
SecurityPro/
├── backend/
│   ├── server.py              # FastAPI app, lifespan, router registration, /api/organization
│   ├── seed.py                # idempotent seed (org, admin user, zones/regions, store, asset types, items)
│   ├── alembic.ini, alembic/  # env.py (async), 22 migrations in versions/
│   ├── db/                    # session.py (engine), dependencies.py (get_db), base.py (model imports for Alembic)
│   ├── models/                # SQLAlchemy models (+ legacy Mongo-era pydantic in models/__init__.py)
│   ├── schemas/               # base.py, auth.py only
│   ├── routers/               # 23 files (22 registered; assets.py is dead)
│   ├── middleware/zone_scope.py
│   ├── services/storage_service.py
│   ├── utils/auth.py          # JWT + password hashing + get_token_data dependency
│   ├── crud/                  # empty package
│   ├── tests/                 # 6 pytest files (mostly HTTP integration tests against a live server)
│   ├── Dockerfile, cloudbuild.yaml, requirements.txt, requirements-prod.txt
│   └── misc one-off scripts: backup_db.py, check_*.py, create_*.py, full_reset_db.py, verify_zones.py,
│       test_regions.py, test_simple_regions.py, *.sql backups
├── frontend/
│   ├── index.html, vite.config.js, tailwind.config.js, postcss.config.js, components.json (shadcn)
│   ├── nginx.conf, Dockerfile, cloudbuild.yaml, cloudbuild.deploy.yaml
│   ├── craco.config.js + plugins/health-check/  # CRA leftovers, unused by Vite
│   └── src/
│       ├── main.jsx, App.js, index.css, App.css
│       ├── context/AuthContext.js
│       ├── lib/ (api.js, queryClient.js, utils.js)
│       ├── hooks/ (useFilterState, useSubmit, useZoneScope, use-toast)
│       ├── services/ (21 service modules + serviceFactory.js)
│       ├── components/ (layout/, common/, forms/, employees/, ui/ [47 shadcn files], EmployeeAutocomplete, ProtectedRoute)
│       ├── constants/ (userRoles.js, contactOptions.js)
│       ├── utils/ (currency, errors, fileSize, jwt, response)
│       └── pages/ (38 page components)
├── docs/                      # this documentation
├── memory/PRD.md              # original product requirements (partially stale)
├── tests/                     # empty package
├── docker-compose.yml         # local api (8000) + web (5173→80)
├── deploy.ps1, deploy.sh, quick-update.ps1, check-status.ps1, validate-deployment.ps1
├── DEPLOYMENT_GUIDE.md        # GCP Cloud Run deployment
├── README.md                  # STALE (describes MongoDB setup)
└── design_guidelines.json     # UI design tokens/guidelines
```

File counts (tracked in git): backend 104 `.py` files (23 routers, 17 model modules, 19 migrations);
frontend/src 136 files (89 excluding the 47 shadcn `components/ui` files).

## Environment Variables

`backend/.env.example` (added 2026-12-16) lists the variable names with placeholder values only.
The list below is derived from every `os.getenv` / `os.environ` / `import.meta.env` read in the code.
Backend loads `backend/.env` via `python-dotenv` (`server.py`, `db/session.py`, `alembic/env.py`, `seed.py`).

### Backend

| Variable | Read in | Default | Description |
|---|---|---|---|
| `DATABASE_URL` | `db/session.py`, `alembic/env.py`, `check_user.py` | `postgresql+asyncpg://postgres:postgres@localhost:5432/securitypro` | SQLAlchemy async URL. Must use the `postgresql+asyncpg://` driver. If it contains `sslmode=require`, the code strips `sslmode`/`channel_binding` from the query string and passes `connect_args={"ssl": "require"}` to asyncpg (Neon-style URLs work as-is). |
| `JWT_SECRET_KEY` | `utils/auth.py` | `"security-ops-super-secret-key-change-in-production"` | HS256 signing key for access + refresh tokens. **Insecure default — must be set in every deployed env.** |
| `CORS_ORIGINS` | `server.py` | `*` | Comma-separated list of allowed origins. `allow_credentials=True` is always set. |
| `GCS_BUCKET_NAME` | `services/storage_service.py` | `securitypro-media` | Bucket for employee photos and documents. |
| `GOOGLE_APPLICATION_CREDENTIALS` | `services/storage_service.py` | `./gcs-key.json` | Three modes: (1) a path to an existing key file → key-based signing; (2) a string starting with `{` (JSON key content, e.g. from Secret Manager) → key-based signing; (3) anything else → Application Default Credentials / Workload Identity, signing via IAM access token. |
| `MEDIA_CDN_BASE_URL` | `services/storage_service.py` | unset | If set, `get_view_url()` returns `<base>/<gcs_path>` instead of a signed URL (photos only; documents always use signed URLs). |
| `CDN_BASE_URL` | `services/storage_service.py` | unset | Fallback alias for `MEDIA_CDN_BASE_URL`. |
| `PORT` | `backend/Dockerfile` CMD | `8080` | Uvicorn port inside the container (Cloud Run injects it). |
| `GCS_PROJECT_ID` | *nowhere in code* | — | Listed in `DEPLOYMENT_GUIDE.md` and deploy scripts but never read. |
| `BEEM_API_KEY`, `BEEM_SECRET_KEY`, `BEEM_SENDER_ID` | `services/beem.py` | unset | Beem SMS credentials (HTTP Basic) and sender ID. Required only when `SMS_DRY_RUN=false`; never logged or stored. |
| `SMS_DRY_RUN` | `services/beem.py` | `true` | Anything but exactly `false` (case-insensitive) = dry-run: no provider call, fake `dryrun-…` ids. |
| `SMS_MAX_RECIPIENTS` | `services/beem.py`, `routers/sms.py` | `1000` | Most valid recipients per campaign; also caps the provider batch size (Beem max 1000). |
| `SMS_DISPATCH_TOKEN` | `routers/sms.py` | unset | Shared secret for `POST /api/sms/dispatch` (Cloud Scheduler). Unset = 503. |

### Frontend

| Variable | Read in | Default | Description |
|---|---|---|---|
| `VITE_API_URL` | `src/lib/api.js` | `http://localhost:8000` | Backend origin (no `/api` suffix; `/api` is appended). Baked at **build time** — passed as a Docker build arg (`frontend/Dockerfile`, `frontend/cloudbuild.yaml` substitution `_VITE_API_URL`, `docker-compose.yml`). |
| `REACT_APP_BACKEND_URL` | `src/lib/api.js` (fallback via `process.env`), `backend/tests/*.py` | — | Legacy CRA variable. Only effective if `process` exists at runtime (it does not under Vite). The backend integration tests use it as their base URL. |
| `NODE_ENV`, `ENABLE_HEALTH_CHECK` | `frontend/craco.config.js` | — | CRA/craco leftovers; not used by the Vite build. |

### Seeded defaults (not env vars, but relevant)

`seed.py` runs on every backend start. If organization slug `secureops-demo` does not exist it creates
it plus admin user **`admin@securityops.com` / `Admin123!`** (role `admin`). It then seeds 3 zones /
9 regions (only if the org has no zones) and a "Central Store" with 5 asset types and 5 items (only if
no store exists).

## Tech Stack Versions

### Backend — `backend/requirements.txt` (dev) / `requirements-prod.txt` (Docker)

| Package | Version spec | Purpose |
|---|---|---|
| fastapi | ==0.110.1 | Web framework |
| uvicorn | ==0.25.0 | ASGI server |
| sqlalchemy[asyncio] | >=2.0.0 | ORM (async) |
| asyncpg | >=0.29.0 | Async PostgreSQL driver (runtime) |
| psycopg2-binary | >=2.9.7 | Sync driver (scripts) |
| alembic | >=1.13.0 | Migrations |
| pydantic | >=2.6.4 | Validation (v2 API: `model_dump`, `field_validator`, `model_validate`) |
| email-validator | >=2.2.0 | `EmailStr` |
| python-jose | >=3.3.0 | JWT encode/decode (used) |
| pyjwt | >=2.10.1 | Installed, not imported |
| passlib | >=1.7.4 | Password hashing context |
| bcrypt | ==4.1.3 | bcrypt backend (pinned for passlib compatibility) |
| python-dotenv | >=1.0.1 | `.env` loading |
| python-multipart | >=0.0.9 | File uploads |
| google-cloud-storage | >=2.14.0 | GCS |
| cryptography | >=42.0.8 | JWT/GCS signing deps |
| boto3 | >=1.34.129 | Installed, not imported |
| requests, requests-oauthlib | >=2.31.0 / >=2.0.0 | Tests (`requests`), otherwise unused |
| pandas, numpy | >=2.2.0 / >=1.26.0 | Not imported by app code (pandas transitively provides `python-dateutil`, which `routers/contracts.py` imports) |
| jq, typer, tzdata | >=1.6.0 / >=0.9.0 / >=2024.2 | Not imported by app code |
| pytest, black, isort, flake8, mypy | dev only | Tooling (not in prod requirements) |
| emergentintegrations | ==0.1.0 | Dev only (emergent.sh), not imported |

Runtime: `python:3.11-slim` (backend Dockerfile).

### Frontend — `frontend/package.json`

| Package | Version | Purpose |
|---|---|---|
| react / react-dom | ^19.0.0 | UI |
| react-router-dom | ^7.5.1 | Routing (`BrowserRouter`, `useSearchParams`) |
| @tanstack/react-query | ^5.81.5 | Server state (v5 API: `placeholderData`, `gcTime`, `isPending`) |
| axios | ^1.8.4 | HTTP client |
| vite / @vitejs/plugin-react | ^6.3.6 / ^4.5.2 | Build/dev server |
| tailwindcss / tailwindcss-animate / autoprefixer / postcss | ^3.4.17 / ^1.0.7 / ^10.4.20 / ^8.4.49 | Styling |
| @radix-ui/react-* (27 packages) | various ^1–^2 | shadcn/ui primitives |
| class-variance-authority, clsx, tailwind-merge | ^0.7.1, ^2.1.1, ^3.2.0 | `cn()` helper / variants |
| lucide-react | ^0.507.0 | Icons |
| sonner | ^2.0.3 | Toasts (the app uses `toast` from `sonner`) |
| cmdk | ^1.1.1 | Command/combobox (EmployeeAutocomplete, client search) |
| date-fns | ^4.1.0 | Installed; dates are mostly formatted with `toLocaleDateString` |
| recharts | ^3.6.0 | Installed; no charts currently rendered |
| react-hook-form, @hookform/resolvers, zod | ^7.56.2, ^5.0.1, ^3.24.4 | Installed (shadcn `form.jsx`); **no page uses them** — forms are hand-rolled |
| react-day-picker, embla-carousel-react, input-otp, next-themes, react-resizable-panels, vaul | various | shadcn component deps, mostly unused |
| eslint 9.23 + plugins | dev | Linting (no lint script defined) |

Node runtime for builds: `node:18-slim`; production static server: `nginx:alpine` with SPA fallback
(`try_files $uri /index.html`) and gzip.

Scripts: `npm run dev` (vite), `npm run build`, `npm run preview`. There is no lint script or browser test runner. Focused Node checks:
`node --test src/utils/response.test.mjs src/utils/labelPrinting.test.mjs src/pages/SiteDetail.test.mjs`. Labels render plain text for manual unit-code entry, with no label-generation dependency.

## Site manager extension (2026-11-03)
`middleware/site_scope.py` mirrors the zone-scope helper; `middleware/permissions.py` adds an API dependency specifically for site-manager authorization, leaving existing role checks in place. Site-assignment routes are in `routers/users.py`; events use `models/event.py` and `routers/events.py`. The roles table now stores a seeded system site-manager policy; existing roles still use inline checks. Migration head: `d5b8e1f3a7c4`.

Individual asset tracking (Phase 1): `routers/stores.py` (`/stores`), `routers/asset_units.py` (`/asset-units`), `utils/asset_units.py`
(code format, role sets, 409 guards, atomic serial allocation), `middleware/store_scope.py` (zone scope through `stores.region_id`), models
`AssetUnit`/`AssetUnitCounter`/`AssetUnitEvent` in `models/inventory.py`. Tests: `tests/test_asset_unit_rules.py` (offline),
`tests/test_asset_units_db.py` (Docker DB).
Phase 3 (read-only reporting): `utils/asset_unit_reports.py` (reconciliation unit sections, issued-unit totals, CSV rows; pure helpers are
offline-testable), used by `routers/reports.py`, `issuances.py`, `dashboard.py`, `store.py`. Tests: `tests/test_asset_unit_reports.py`
(offline), `tests/test_asset_unit_reports_db.py` (Docker DB), `tests/test_employee_asset_report.py` (endpoint against SQLite stubs).

