---
last_updated: 2026-12-16
status: curated overview; verified against code on 2026-11-03 unless marked Unverified
---

# Architecture

Short map of how the system fits together and where to extend it. Detail lives in [CODEBASE.md](CODEBASE.md) (layout, stack,
env), [API.md](API.md), [DATABASE.md](DATABASE.md), [FRONTEND.md](FRONTEND.md).

## Shape

```
Browser (React SPA, nginx on Cloud Run)
  pages -> services/*Service.js -> lib/api.js (axios, JWT) ──HTTPS /api──►
FastAPI (backend/server.py, Cloud Run, 1 uvicorn worker)
  routers/*.py  (schemas + rules + queries together; no service layer)
  Depends: get_token_data (JWT: sub, org_id, role) · get_db (AsyncSession) · get_zone_ids_for_user
  startup: seed_database() + run_contract_expiry_check()
  ├── PostgreSQL (Neon)   via asyncpg, Alembic migrations
  └── GCS bucket          via services/storage_service.py (object paths in DB, signed URLs on read)
```

## Modules (backend `routers/` ↔ frontend `pages/` + `services/`)

| Area | Router(s) | Notes |
|---|---|---|
| Auth, users, zone assignments | `auth.py`, `users.py` | JWT HS256, 30 min access; admin/director manage users |
| Employees (HR) | `employees.py` (largest file) | profile, bank, referees, NOK, docs, photo, periods, offboard/rehire, asset overview, completion score, `employee_type` |
| Contracts | `contracts.py` | 3/6-month lifecycle; legacy endpoints still live in `employees.py` (KI-05) |
| Geography | `zones.py`, `regions.py` | Zone → Region → Sites/Employees |
| Clients & sites | `clients.py`, `sites.py` | site deactivation approval workflow + notifications |
| Allocations | `allocations.py` | guard ↔ site, transfers, history |
| Daily logs | `daily_logs.py` | two-shift log per site per day, attendance, incidents |
| Inventory | `inventory.py`, `issuances.py`, `guard_kit.py`, `asset_types.py`, `store.py`, `write_offs.py` | one store per org |
| Payroll, invoices | `payrolls.py`, `invoices.py` | floats, string dates; payments backend-only |
| Reports, dashboard, notifications, files | `reports.py`, `dashboard.py`, `notifications.py`, `files.py` | |
| Dead | `assets.py` (+ `models/asset.py`) | not registered |

## Cross-cutting flows

- **Request**: JWT → `org_id`/`role` → handler adds `org_id` filter → zone filter for `zone_manager` → commit via `get_db`.
- **Employee lifecycle** (the data that must never break): create → contract (active, auto-expiry) → allocate to site
  (sync `availability_status`/`current_site_id`) → issue kit assets → payroll uses the active contract salary →
  offboard (closes period, ends contract + allocation, handles assets) → rehire. Rules: [DOMAIN.md](DOMAIN.md).
- **Files**: upload → GCS path stored → signed URL generated per response (60 min) or `MEDIA_CDN_BASE_URL`.
- **Background work**: none. Contract expiry runs only at process start and via `POST /api/contracts/run-expiry-check` (KI-36).
- **Integrations**: GCS; Beem Africa SMS (bulk SMS, backend only since 2026-12-16, dry-run by default: `services/beem.py`). No email/payment providers (forgot-password is a placeholder).

## Where to extend (and the seams that exist)

- New module: model + migration (`.claude/rules/backend-db.md`), router registered in `server.py`, service + page on the frontend.
  Template in [AGENT_QUICKSTART.md](AGENT_QUICKSTART.md).
- Authorization is inline and sparse today (KI-20/21). The natural seam is a shared dependency
  (`require_roles(...)`) used by routers; not built yet. Roadmap: [ROADMAP.md](ROADMAP.md).
- Business logic is in routers; extract to `services/` only when a rule is needed by two routers (e.g. `build_kit_summary` in
  `guard_kit.py` is already shared with `employees.py`).
- Scheduling: nothing exists yet. The SMS module exposes the first token-protected endpoint for it (`POST /api/sms/dispatch`, KI-66); Cloud Scheduler is not set up.

## Unverified
- Cloud Run configuration beyond what the deploy scripts set; Neon plan/backup settings; any monitoring/alerting.

## Site-manager extension (2026-11-03)
Site managers use active user-to-site assignments independently of zones. Scoped list queries use `middleware/site_scope.py`; the API-level `enforce_site_manager_permissions` dependency denies restricted modules/mutations and guards detail access for this new role. Events adds a model/router/service/page following the module conventions above. Existing roles retain inline authorization.

