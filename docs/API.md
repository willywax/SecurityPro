---
last_updated: 2026-12-31
generated_by: codebase analysis
status: auto-generated — keep in sync when making changes
---

# API Reference

## Base URL

- **Local**: `http://localhost:8000/api` (`uvicorn server:app --reload --port 8000`, or `docker-compose up` → `api` service on 8000).
- **Production**: Cloud Run service `securitypro-backend` (container listens on `$PORT`, default 8080), prefix `/api`.
- All routers are mounted under one `APIRouter(prefix="/api")` in `backend/server.py`.
- `redirect_slashes = False` on both the app router and the api router: **`/api/employees` and
  `/api/employees/` are different paths** — collection routes are declared as `""` (no trailing slash).
- Static legacy uploads are served at `/uploads/...` (outside `/api`).
- OpenAPI docs: FastAPI defaults (`/docs`, `/redoc`, `/openapi.json`) are enabled.
- Errors use FastAPI's default shape: `{"detail": "message"}` for `HTTPException`, and
  `{"detail": [{"loc": [...], "msg": "...", "type": "..."}]}` (HTTP 422) for validation errors. The
  frontend helper `formatApiError()` (`frontend/src/utils/errors.js`) flattens both.

### Common response shapes

Paginated list endpoints return:

```json
{ "<plural_key>": [ ... ], "total": 123, "page": 1, "page_size": 50, "total_pages": 3 }
```

where `<plural_key>` is `employees`, `clients`, `sites`, `payrolls`, `invoices`, `users` or
`issuances`. The frontend's `unwrapListResponse(response, key)` maps this to
`{ data, total, page, pageSize, totalPages }`.

Other list endpoints (zones, regions, allocations, daily logs, notifications, asset types, guard kit,
transactions…) return a bare JSON array.

## Authentication

Implemented in `backend/utils/auth.py` and `backend/routers/auth.py`.

- **Algorithm**: HS256, key `JWT_SECRET_KEY` (insecure default if unset), library `python-jose`.
- **Access token**: 30 minutes. Claims: `sub` (user UUID), `email`, `org_id`, `role` (e.g. `"admin"`),
  `exp`, `type: "access"`.
- **Refresh token**: 7 days. Same claims with `type: "refresh"`. Stored in `refresh_tokens` (one row
  per login).
- **Passing the token**: `Authorization: Bearer <access_token>`. The dependency
  `get_token_data` (`HTTPBearer(auto_error=False)`) returns 401 `"Authentication required"` if
  missing, 401 `"Invalid or expired token"` if invalid/expired, 401 `"Invalid token type"` if a refresh
  token is used as an access token. It returns the decoded claims dict — handlers read
  `token_data["org_id"]`, `token_data["sub"]`, `token_data.get("role")`.
- **The user row is not re-loaded per request**: role and org come from the token. Deactivating a
  user or changing their role takes effect only when their current access token expires (≤30 min) —
  and refresh does not re-check the user either.
- **Refresh flow (backend)**: `POST /api/auth/refresh {refresh_token}` → verifies JWT signature/expiry
  and `type == "refresh"`, checks a non-revoked row with that exact token exists, returns a new access
  token (the refresh token is not rotated).
- **Refresh flow (frontend)**: **not implemented.** `lib/api.js` treats any 401 as logout (clears
  `localStorage` tokens and redirects to `/login`). The stored refresh token is never used.
- **Logout**: `POST /api/auth/logout` revokes *all* of the user's refresh tokens. Access tokens remain
  valid until expiry (stateless).
- **Password hashing**: bcrypt via passlib `CryptContext(schemes=["bcrypt"])`.
- **Tenant isolation**: every data query must filter `Model.org_id == UUID(token_data["org_id"])`.
- **Zone scoping**: `middleware/zone_scope.get_zone_ids_for_user(user_id, role, org_id, db)` →
  `None` for `admin`/`director`/`hr` (full access), otherwise the list of active
  `user_zone_assignments.zone_id` values (possibly empty). Applied only where noted below.

## Role Permissions Matrix

Roles in use: `admin`, `director`, `hr`, `zone_manager`. Legacy enum values `manager`, `supervisor`,
`guard`, `viewer` exist; a user with one of them is treated like a zone-scoped user with no zones
by `get_zone_ids_for_user` (empty list), except where `manager` is explicitly allowed (site
deactivation approval).

Legend: ✅ allowed · 🔒 zone-scoped (only data in the user's assigned zones) · ❌ 403 from backend ·
**UI-hidden** = backend allows it but the frontend hides the nav/buttons for that role.

**Most endpoints have no role check at all** — any authenticated user of the org can call them. The
table reflects what the backend actually enforces.

| Module / action | admin | director | hr | zone_manager | Enforced where |
|---|---|---|---|---|---|
| Login / me / logout / refresh | ✅ | ✅ | ✅ | ✅ | — |
| Users: list/create/update, user zones | ✅ | ✅ | ❌ | ❌ | `users.py` `ALLOWED_MANAGEMENT_ROLES` |
| Admin dashboard `GET /dashboard` | ✅ | ✅ | ✅ | ✅ (not scoped; UI shows ZM dashboard instead) | none |
| Zone-manager dashboard | ❌ | ❌ | ❌ | 🔒 | `dashboard.py` role == zone_manager |
| Employees: list | ✅ | ✅ | ✅ | 🔒 | `employees.py` get_employees |
| Employees: create/update/delete/detail + sub-resources (bank, referees, NOK, history, documents, photo, contracts-legacy, offboard, rehire) | ✅ | ✅ | ✅ | ✅ (not scoped) | none |
| Employees for issuance picker | ✅ | ✅ | ✅ | 🔒 | inline UserZoneAssignment filter |
| Issue asset to employee (`/employees/{id}/assets/issue`) | ✅ | ✅ | ✅ | 🔒 (employee's region must be in ZM zones) | `GUARD_KIT_MANAGE_ROLES ∪ {zone_manager}` |
| Bulk return / absconded (`/employees/{id}/assets/bulk-return`) | ✅ | ✅ | ✅ | ✅ (count lines not scoped; unit returns 🔒, unit absconded ✗) | none for counts; units: see asset-units |
| Issue / return units (`/asset-units/issue`, `/return`) | ✅ | ✅ | ✅ | 🔒 guard + store in ZM zones, employees only | `ISSUE_ROLES` |
| Abscond / recover units, offboard that touches units | ✅ | ✅ | ✅ | ✗ | `WRITE_ROLES` |
| Contracts: create/patch/terminate/renew/run-expiry-check | ✅ | ✅ | ✅ | ✅ | none |
| Contracts: extend | ✅ | ❌ | ✅ | ✅ (not scoped) | `EXTEND_ALLOWED_ROLES = {admin, hr, zone_manager}` |
| Clients: list | ✅ | ✅ | ✅ | 🔒 (clients with ≥1 site in ZM zones) | clients.py |
| Clients: create/detail/update/delete/sites | ✅ | ✅ | ✅ | ✅ (not scoped) | none |
| Sites: list | ✅ | ✅ | ✅ | 🔒 | sites.py |
| Sites: create/detail/update/delete | ✅ | ✅ | ✅ | ✅ (not scoped) | none |
| Sites: request deactivation | ✅ | ✅ | ✅ | ✅ | none ("any authenticated user") |
| Sites: approve/reject deactivation, reactivate | ✅ | ✅ | ❌ | ❌ | `APPROVER_ROLES = {admin, director, manager}` |
| Zones: list | ✅ | ✅ | ✅ | 🔒 | zones.py |
| Zones: create/detail/update/delete, managers | ✅ | ✅ | ✅ | ✅ (UI-hidden) | none |
| Regions: all | ✅ | ✅ | ✅ | ✅ (not scoped, UI-hidden) | none |
| Regions: set/change `region_code` | ✅ | ✅ | ✅ | ❌ | `WRITE_ROLES` in `regions._set_region_code` |
| Allocations: allocate / deallocate | ✅ | ✅ | ✅ | 🔒 (site's zone) | `_check_zone_access` |
| Allocations: transfer | ✅ | ✅ | ✅ | 🔒 (both sites' zones) | inline |
| Allocations: read endpoints (available guards, site guards, history, transfers, zone overview) | ✅ | ✅ | ✅ | ✅ (not scoped) | none |
| Daily logs: check / submit | ✅ | ✅ | ✅ | 🔒 (site's zone) | `authorize_site` |
| Daily logs: list / site logs / detail | ✅ | ✅ | ✅ | 🔒 | `list_impl`, `get_log` |
| Reports: employee report | ✅ | ✅ | ✅ | 🔒 | reports.py |
| Reports: contract-expiry counts | ✅ | ✅ | ✅ | ✅ (not scoped) | none |
| Payroll: all | ✅ | ✅ | ✅ | ✅ (UI-hidden) | none |
| Invoices & payments: all | ✅ | ✅ | ✅ | ✅ (UI-hidden) | none |
| Legacy `/store`, asset types, inventory CRUD/receive/write-off/adjust | ✅ | ✅ | ✅ | ✅ (edit buttons UI-hidden for ZM) | none |
| Inventory: set `short_code` / `tracking_mode` (create or update) | ✅ | ✅ | ✅ | ❌ | inline `WRITE_ROLES` |
| Stores `/stores`: list / detail | ✅ | ✅ | ✅ | 🔒 (store's region in ZM zones; the central store is hidden) | `require_read_role` + `store_scope` |
| Stores: create / update | ✅ | ✅ | ✅ | ❌ | `require_write_role` |
| Asset units: list / detail / summary / by-code / labels | ✅ | ✅ | ✅ | 🔒 (unit's store in ZM zones) | `require_read_role` + `store_scope` |
| Reports: `POST /reports/employee-assets` | ✅ | ✅ | ✅ | 🔒 (zone/region in ZM zones; unit sections by the holder's/store's zone, see below) | `READ_ROLES` + `get_zone_ids_for_user` |

`site_manager` is stopped before any handler by `enforce_site_manager_permissions` (attached to the whole `/api` router): non-GET is
always 403 and GET works only on employees, sites, clients, daily-logs, events, allocations and organization. So `/reports`, `/issuances`,
`/dashboard`, `/store`, `/stores`, `/inventory` and `/asset-units` are all 403 for that role; the explicit `READ_ROLES` checks in the unit
code are defence in depth if that allowlist ever grows.
| Asset units: register / replace / write-off | ✅ | ✅ | ✅ | ❌ | `require_write_role` |
| Issuances: `POST /issuances` | ✅ | ✅ | ✅ | 🔒 employee-type only, employee in ZM zones | inline |
| Issuances: list | ✅ | ✅ | ✅ | 🔒 assigned zones | zone_scope helper |
| Issuances: return | ✅ | ✅ | ✅ | ✅ (not scoped) | none |
| Guard kit: list | ✅ | ✅ | ✅ | ✅ | none |
| Guard kit: create/update | ✅ | ✅ | ✅ | ❌ | `GUARD_KIT_MANAGE_ROLES = {admin, director, hr}` |
| Guard kit: delete | ✅ | ✅ | ❌ | ❌ | `GUARD_KIT_DELETE_ROLES = {admin, director}` |
| Write-off register | ✅ | ✅ | ✅ | ✅ | none |
| Notifications (own only) | ✅ | ✅ | ✅ | ✅ | filtered by `user_id = sub` |
| Files: signed URL | ✅ | ✅ | ✅ | ✅ (org-checked, not zone-scoped) | path must belong to org |
| SMS: preview / create campaign | ✅ | ✅ | ✅ | 🔒 (employees in ZM zones only; client ids / manual numbers → 403) | `routers/sms.py` `_auth` + `get_zone_ids_for_user` |
| SMS: list / detail / cancel / process campaigns | ✅ | ✅ | ✅ | 🔒 (own campaigns only) | `routers/sms.py` `_get_campaign` |
| SMS: provider balance | ✅ | ✅ | ✅ | ❌ | `FULL_ROLES` |
| SMS: `POST /sms/dispatch` (Cloud Scheduler) | — | — | — | — | shared token `SMS_DISPATCH_TOKEN`, no JWT |

Frontend nav visibility (`components/layout/Sidebar.js`): zone managers see Dashboard, Employees,
Clients, Sites, Allocations, Daily Logs, Reports, and Assets → Stores (read-only) + Inventory + Issuances only. They do not
see Zones, Regions, Payroll, Invoices, Settings, Write-offs, Asset Types, Guard Kit. Users nav
shows for `admin`/`director` only. **Routes themselves are not role-guarded** — `ProtectedRoute` only
checks that a token exists.

## Endpoints by Module

Unless stated otherwise every endpoint requires `Authorization: Bearer <access token>` and is scoped to
the caller's `org_id`. "Auth: any" = any authenticated role.

### Health & Organization
File: `backend/server.py`

GET /api
  Auth: none
  Returns: `{message: "Lakezone Security API", status: "healthy"}`

GET /api/health
  Auth: none
  Returns: `{status: "healthy", service: "security-ops-api"}`

GET /api/organization
  Auth: any
  Returns: `{id, name, slug, logo_url, accent_color (default "#0F172A"), address, phone, email, website, bank_details}`
  Current company name: Lakezone Security. Shared frontend branding (`constants/branding.js`)
  uses the motto "Be safe like fish in water" on authentication screens, sidebar and printed reports/invoices.

---

### Authentication
Base: `/api/auth` · File: `backend/routers/auth.py`

POST /api/auth/login
  Auth: none
  Body: `{email: EmailStr, password: str, remember_me: bool=false}` (`remember_me` is ignored)
  Returns: `{access_token, refresh_token, token_type: "bearer", user: UserResponse}` where
  UserResponse = `{id, org_id, email, first_name, last_name, role, is_active, last_login, employee_id, created_at, updated_at, created_by}`
  Business rules: 401 "Invalid email or password" (email match is exact/case-sensitive); 403 "Account is deactivated"; inserts a refresh_tokens row; sets `last_login`.

POST /api/auth/refresh
  Auth: none (refresh token in body)
  Body: `{refresh_token}`
  Returns: `{access_token, token_type}`
  Business rules: 401 if JWT invalid, wrong type, or token row missing/revoked. Does not rotate the refresh token or check `users.is_active`.

POST /api/auth/logout
  Auth: any
  Returns: `{message: "Successfully logged out"}` — revokes all of the user's refresh tokens.

GET /api/auth/me
  Auth: any
  Returns: UserResponse (404 if the user row no longer exists).

POST /api/auth/forgot-password
  Auth: none
  Body: `{email}`
  Returns: `{message: "If an account with that email exists, a password reset link has been sent."}`
  Business rules: **placeholder** — sends nothing, no reset tokens exist.

---

### Users Management
Base: `/api/users` · File: `backend/routers/users.py`

GET /api/users
  Auth: admin, director
  Params: `page=1`, `page_size=20 (≤100)`, `search` (first/last/email ilike), `role`, `is_active`
  Returns: `{users: [UserResponse + employee_name], total, page, page_size, total_pages}` (ordered created_at desc)

POST /api/users
  Auth: admin, director
  Body: `{email, password, first_name, last_name, role: UserRole, employee_id?: UUID, is_active=true}`
  Returns: 201 user list item
  Business rules: email lower-cased and unique per org (case-insensitive) → 400; employee must exist in org and not be linked to another user → 404/400. No password policy.

PUT /api/users/{user_id}
  Auth: admin, director
  Body: any subset of `{email, password, first_name, last_name, role, employee_id, is_active}`
  Returns: user list item
  Business rules: same uniqueness checks; password re-hashed if provided; sets `created_by` if it was null. There is no DELETE — deactivate with `is_active=false`.

GET /api/users/{user_id}/zones
  Auth: admin, director
  Returns: `[{zone_id, zone_name, assigned_date}]` (active assignments)

POST /api/users/{user_id}/zones
  Auth: admin, director
  Body: `{zone_ids: [UUID]}`
  Returns: `[{zone_id, zone_name, assigned_date}]`
  Business rules: **replaces** assignments — all active rows → `inactive`, new `active` rows inserted; 404 if a zone is not in org. Does not check the user's role.

---

### Dashboard
Base: `/api/dashboard` · File: `backend/routers/dashboard.py`

GET /api/dashboard
  Auth: any (not zone-scoped)
  Returns: `{stats: {total_employees, active_employees, active_clients, active_sites, outstanding_assets, active_users, unassigned_guards}, recent_activity: [{id, type: employee|client|site|asset, title, description, created_at, href}]}` — recent_activity = newest 3 of each type, merged, top 6.
  Business rules: `outstanding_assets = Σ(quantity_issued − quantity_returned)` **plus the individually tracked units that are `issued` right now** (admin/director/hr: all; zone_manager: units held by guards/sites in their zones, while the bulk part is still org-wide; lost, absconded and in-store units are not counted); `unassigned_guards` = active employees with availability `available`.

GET /api/dashboard/zone-manager
  Auth: zone_manager only (403 otherwise)
  Returns: `{zones: [{zone_id, zone_name, region_count, employee_count, site_count}], summary: {total_employees, available_guards, allocated_guards, total_sites, total_clients, contracts_expiring_soon, pending_asset_requests: 0, open_events: 0, unsubmitted_logs_today}, todays_logs: [{site_id, site_name, logs_submitted_today, last_log_time, overall_status, guards_present, guards_total, morning_submitted, evening_submitted, log_status, log_id}], recent_events: [], pending_requests: [], allocation_gaps: [{site_id, site_name, allocated_guards: 0}], no_zones_message?}`
  Business rules: only **active** sites in the user's zones; "expiring soon" = active contract ending within 30 days; unsubmitted = active sites without a `complete` log today; allocation_gaps = sites with zero active allocations. `pending_asset_requests`, `open_events`, `recent_events`, `pending_requests` are hard-coded empty (no Events module exists).

---

### Employees
Base: `/api/employees` · File: `backend/routers/employees.py`

EmployeeResponse (used by most endpoints): all `employees` columns plus `region_name`, `zone_name`,
`current_site_name`, `photo_url` (signed/CDN URL from `photo_path`, else normalized legacy
`/uploads/...` path), `kit_score` ("issued/total"), `kit_complete`, `completion_percent`.

POST /api/employees
  Auth: any
  Body: required `first_name`, `last_name`, `nationality`, `phone_1`, `physical_address` (≥5 chars), `job_title`; optional `middle_name, gender, date_of_birth, marital_status, nin (exactly 20 digits), phone_2, email, region, region_id, postal_address, education_background, employment_status (default active), hire_date, date_joined, termination_date, notes`. Phones must match `^(\+255|0)[67]\d{8}$`.
  Returns: 201 EmployeeResponse
  Business rules: auto-generates `employee_id` (EMP####) and `guard_no` (G####); `date_joined` → `hire_date`; legacy: if only `termination_date` given it is treated as hire date; `region_id` must belong to org. Does **not** create an employment period or contract.

GET /api/employees
  Auth: any — 🔒 zone-scoped (employees whose region is in the ZM's zones)
  Params: `page=1`, `page_size=50 (≤500)`, `search` (first/last name, employee_id, guard_no, phone_1), `status_filter` (EmploymentStatus) or `status_in` (comma list), `availability_status`, `region_id` or `zone_id`, `kit_status` (complete | incomplete | missing_required), `completion_status` (complete=100 | nearly_complete=75–99 | incomplete<75), `sort_by` (`completion_percent` only), `sort_order` (asc|desc), `employee_type` (guard | staff | all, default all), `on_leave` (bool: true = approved leave started and not returned, including overdue returns; false = everyone else; added 2026-12-17), `include_inactive` (bool; admin/director/hr only, else 403). Default list = active+rehired only
  Returns: `{employees: [EmployeeResponse], total, page, page_size, total_pages, counts: {total_active, active_guards, active_staff, unallocated_guards, former_total}}`
  `counts` covers active + rehired employees within the caller's zone scope and ignores every other filter (so tabs/summary cards stay stable); `unallocated_guards` = active guards with `availability_status = available`.
  Business rules: loads **all** matching rows, computes 8-section completion for all of them, filters/sorts in Python, then slices the page. Kit filter only applies if the org has kit items.

GET /api/employees/inactive
  Auth: admin, director, hr only (403 otherwise) — 🔒 zone-scoped
  Query: page, page_size (default 10), search, departure_reason (resigned|terminated|absconded|contract_expired|other), zone_id, region_id, date_from, date_to (on last_working_date)
  Returns: `{employees: [EmployeeResponse + departure_reason, last_working_date], total, page, page_size, total_pages}` — only resigned/terminated/absconded/inactive; each row includes `employee_type` and `total_employment_periods`.

GET /api/employees/for-issuance
  Auth: any — 🔒 non-full-access roles limited to assigned zones
  Params: `search`, `zone_id`, `region_id`, `page=1`, `page_size=50 (≤100)`
  Returns: `{employees: [{id, employee_id, guard_no, photo_url, first_name, last_name, phone_1, region_id, region_name, zone_name, current_site_name, availability_status}], total, page, page_size, total_pages}`
  Business rules: only `active`/`rehired` employees; single joined query.

GET /api/employees/{employee_id}
  Auth: any (not zone-scoped)
  Returns: EmployeeResponse (no kit/completion fields populated)

PUT /api/employees/{employee_id}
  Auth: any
  Body: any subset of the create fields (no validators run on update; `employment_status` can be set directly)
  Returns: EmployeeResponse

DELETE /api/employees/{employee_id}
  Auth: any
  Returns: `{message}` — **hard delete**, ORM-cascades bank accounts, referees, NOK, contracts, documents (DB rows only — GCS files are not deleted), history, payrolls, zone-manager rows, periods. `site_allocations` and `transfers` have no delete cascade → the delete fails with 500 (IntegrityError on NOT NULL `employee_id`) for any employee who was ever allocated to a site. A linked `users.employee_id` is set to NULL.

GET /api/employees/{employee_id}/completion
  Auth: any
  Returns: `{overall_percent, sections: {basic_details, photo, bank_details, referee, next_of_kin, contract, assets, documents}}` each `{percent, complete, missing_fields?, kit_score?}`
  Business rules: 8 sections × 12.5%. basic_details checks 11 fields (first_name, last_name, gender, date_of_birth, nationality, nin, phone_1, physical_address, hire_date, employment_status, job_title); photo = has `photo_path`; bank/referee/NOK = at least one complete row; contract = has an active contract; assets = % of **required** kit items currently issued (100% if org has no kit or no required items); documents = at least one document row.

GET /api/employees/{employee_id}/issued-assets
  Auth: any
  Returns: `[{id, item_id, item_name, asset_type_name, quantity_issued, quantity_returned, outstanding_quantity, issue_date, expected_return_date, actual_return_date, issue_condition, return_condition, status, notes, is_overdue}]` (all issuances, N+1 lookups)

GET /api/employees/{employee_id}/assets
  Auth: any
  Returns: `[AssetIssuanceResponse]` = `{issuance_id, item_id, item_name, asset_type_name, quantity_issued, quantity_returned, quantity_outstanding, issue_date, expected_return_date, issue_condition, return_status, is_overdue, unit_cost, is_kit_item, is_required_kit}` — all issuances, any status.

GET /api/employees/{employee_id}/assets/overview
  Auth: any
  Returns: `{active_issuances: [AssetIssuanceResponse where quantity_outstanding > 0], kit_summary: {total_kit_items, required_items, issued_kit_items, issued_required, kit_score, required_score, kit_complete, missing_required: [{item_id, item_name}], missing_optional}, available_inventory: [{item_id, item_name, asset_type_name, available_count, unit_cost, is_kit_item, is_required_kit, already_issued_to_employee, tracking_mode, short_code}], active_units: [HeldUnit]}`
  Phase 2: `active_units` = units the employee holds (status `issued`); empty for roles without unit access. `available_inventory` now includes individual items (`tracking_mode = individual`): `available_count` = units `in_store` (zone managers: only stores in their zones) and they are issued by unit code, not quantity. A kit item counts as held when the guard has an outstanding count issuance **or at least one issued unit** of it; `lost`/`absconded` units never count. (site_manager gets 403 from the permission dependency.)

GET /api/employees/{employee_id}/assets/units
  Auth: admin, director, hr, zone_manager (site_manager 403)
  Returns: `[HeldUnit]` = `{unit_id, unit_code, item_id, item_name, asset_type_name, size, condition, issue_date, store_id, store_name, is_kit_item, is_required_kit}` — units currently `issued` to the employee (the offboard modal and Assets tab). Not zone-scoped (KI-21).

POST /api/employees/{employee_id}/assets/issue
  Auth: admin, director, hr, zone_manager (🔒 ZM: employee's region must be in ZM zones; employees without a region → 403)
  Body: `{item_id, quantity>0, issue_condition="good", issue_date=today, expected_return_date?, notes?}`
  Returns: 201 AssetIssuanceResponse
  Business rules: employee must be `active`/`rehired`; quantity ≤ available; increments `issued_count`; writes issuance (`status=active`, `return_status=pending`) + `issue` transaction.

POST /api/employees/{employee_id}/assets/bulk-return
  Auth: count lines: any (unchanged, KI-20). Unit lines (Phase 2): `unit_returns` need admin/director/hr/zone_manager (🔒 ZM: guard in their zones, receiving store in their zones); `unit_absconded` needs admin/director/hr. Checked before any write.
  Body: `{returns: [{issuance_id, quantity_returned, return_condition, notes?}], absconded: [{issuance_id, quantity_absconded, notes?}], unit_returns?: [{unit_id, condition (good|fair|poor|damaged|lost), notes?}], unit_absconded?: [{unit_id, notes?}], unit_return_date?, unit_receiving_store_id?}` — the unit fields default to empty, so existing clients are unchanged. `unit_return_date` (the client's local date) is **required (400)** when any unit entry is present.
  Returns: `{message, units_returned, units_absconded}`
  Unit rules: units must be `issued` to this employee (404 held by someone else, 409 not issued); same mapping, dates and receiving-store defaults as `POST /asset-units/return`; absconded units keep their holder. Units and count lines share one transaction: any error rolls everything back.
  Business rules: returns — quantity must be 1..outstanding; updates quantity_returned, status and return_status (partially_/fully_returned), decrements `issued_count`, writes `return` transaction. Absconded — quantity capped at outstanding; sets `absconded=true`, `return_status=absconded`, `status=lost`; decrements issued_count **and** current_count, increments written_off_count; writes a `written_off_register` row (reason `absconded`) and a `write_off` transaction. All in one transaction.

Bank accounts:
- POST /api/employees/{id}/bank-accounts — Body `{bank_name, bank_branch?, account_name, account_number}` → 201 `{id, employee_id, bank_name, bank_branch, account_name, account_number, created_at}`
- GET /api/employees/{id}/bank-accounts → list (created_at desc)
- DELETE /api/employees/{id}/bank-accounts/{account_id} → `{message}`

Referees:
- POST /api/employees/{id}/referees — Body `{full_name, referee_relationship (Relationship), phone_number, alternate_phone?, id_type (IDType), id_number, address, occupation, notes?}` → 201 referee
- GET /api/employees/{id}/referees → list
- DELETE /api/employees/{id}/referees/{referee_id} → `{message}`

Next of kin:
- POST /api/employees/{id}/next-of-kin — Body `{full_name, kin_relationship, phone_1, phone_2?, address, occupation, id_type, id_number, notes?}` → 201
- GET /api/employees/{id}/next-of-kin → list
- DELETE /api/employees/{id}/next-of-kin/{kin_id} → `{message}`

Legacy contracts (prefer `/api/contracts`):
- POST /api/employees/{id}/contracts — Body `{contract_type: str, start_date, end_date?, salary, allowances=0 (ignored), status=draft, notes? (ignored)}` → 201 ContractResponse. Numbering = count+1 (can collide with CON numbers from `/contracts`); does **not** expire an existing active contract.
- GET /api/employees/{id}/contracts → list of ContractResponse (start_date desc). **Used by the UI.**
- PUT /api/employees/{id}/contracts/{contract_id} — same body; overwrites type/dates/salary/status regardless of status.
- DELETE /api/employees/{id}/contracts/{contract_id} → hard delete, any status.

GET /api/employees/{employee_id}/active-contract
  Auth: any
  Returns: `{id, contract_number, salary_amount, start_date, end_date, duration_months, job_title_on_contract, status}` or 404 "No active contract found for this employee". Used by PayrollCreate to prefill base salary.

Employment history (previous employers):
- POST /api/employees/{id}/employment-history — Body `{employer, position, start_date, end_date?, responsibilities?, reason_for_leaving?}` → 201 `{id, employee_id, employer, position, start_date, end_date, responsibilities, reason_for_leaving, created_at}`
- GET /api/employees/{id}/employment-history → list (start_date desc)
- DELETE /api/employees/{id}/employment-history/{history_id} → `{message}`

Photos (GCS — current):
- POST /api/employees/{id}/photo — multipart `file` (jpeg/png/webp, ≤5 MB) → `{photo_url, gcs_path}`. Deletes the previous GCS photo; stored under `employees/photos/<employee_id>/<uuid><ext>` with `Cache-Control: public, max-age=31536000, immutable`.
- GET /api/employees/{id}/photo → `{photo_url, gcs_path}` or `{photo_url: null}` (falls back to `/api/employees/{id}/photo/view`).
- GET /api/employees/{id}/photo/view → 302 redirect to the photo URL. **Auth: none, not org-scoped.**
- DELETE /api/employees/{id}/photo → removes GCS photo and legacy local photo → `{message: "Photo removed"}`.

Photos/documents (legacy local disk — do not use):
- POST /api/employees/{id}/upload-photo — multipart, jpeg/png, saved to `/app/backend/uploads/photos/` → EmployeeResponse.
- POST /api/employees/{id}/upload-document — query `document_type, document_name, notes?`, multipart file. **Broken**: constructs `EmployeeDocument(document_name=…, file_path=…)`, columns that do not exist → 500.

Documents (GCS — current):
- POST /api/employees/{id}/documents — multipart `file` (pdf/jpg/jpeg/png/webp, ≤20 MB), query `document_type` (national_id | referee_id | next_of_kin_id | contract | certificate | disciplinary_letter | other), `title`, `notes?` → 201 `{id, employee_id, document_type, title, original_filename, gcs_path, file_size_bytes, mime_type, uploaded_by, uploaded_by_name, uploaded_at, notes, created_at, view_url, download_url}` (URLs signed for 60 min).
- GET /api/employees/{id}/documents → list of the above (only rows with `gcs_path`), fresh signed URLs.
- GET /api/employees/{id}/documents/{doc_id} → one document with fresh URLs.
- DELETE /api/employees/{id}/documents/{doc_id} → deletes GCS object + row → `{message: "Document deleted"}`.

POST /api/employees/{employee_id}/offboard
  Auth: any
  Body: `{departure_reason: resigned|terminated|contract_expired|absconded|other, last_working_date, departure_notes?, end_active_contract=true, asset_returns: [ReturnItem], asset_absconded: [{issuance_id, quantity_absconded, notes?}], unit_returns?: [{unit_id, condition, notes?}], unit_absconded?: [{unit_id, notes?}], unit_return_date? (default last_working_date), unit_receiving_store_id?}`
  Returns: EmployeeResponse + `{assets_returned, assets_absconded, assets_outstanding, units_returned, units_absconded, units_outstanding}`
  Units (Phase 2): **any offboard that touches units, including the automatic abscond of an `absconded` departure that holds units, requires admin/director/hr (403 otherwise); this is checked before any write, so a refused request changes nothing.** The employee's `issued` units are returned/absconded in the same transaction; with an `absconded` departure every unit not listed as returned is marked `absconded` (holder kept). Units not mentioned on a non-absconded departure stay `issued` (`units_outstanding`). Dates: `unit_return_date` may not be in the future or before a touched unit's issue date (400). Count lines keep their existing behaviour (no role check, KI-20).
  Business rules: logs a status-history row (active/rehired → departure status). Only `active`/`rehired` employees (else 400). Outstanding issuances = `return_status in (pending, partially_returned)`. Processes listed returns; if reason is `absconded`, **all** remaining outstanding issuances are absconded (written off), otherwise only listed ones. Closes the current employment period (if `current_period_id` set). Status mapping: resigned→resigned, terminated→terminated, contract_expired→inactive, absconded→absconded, other→inactive; sets `termination_date`. If `end_active_contract`, active contract → `terminated`. Ends the active site allocation, sets availability `available`, clears `current_site_id`. Offboarding is allowed with assets still outstanding.

POST /api/employees/{employee_id}/rehire
  Auth: any
  Body: `{rehire_date, notes?}`
  Returns: EmployeeResponse
  Business rules: logs a status-history row (previous → rehired). Only resigned/terminated/absconded/inactive employees; creates employment period `total_employment_periods + 1`; sets status `rehired`, `hire_date = rehire_date`, clears termination_date, points `current_period_id` to the new period. Does not create a contract.

GET /api/employees/{employee_id}/status-history
  Auth: any (org-scoped; not zone-scoped, like other employee detail endpoints, KI-21)
  Returns: `[{id, previous_status, new_status, changed_by, changed_by_name, changed_at, reason, notes, employment_period_number}]`
  ordered `changed_at DESC`. `changed_by_name` is null for system changes (contract auto-expiry). Statuses are lowercase.

GET /api/employees/{employee_id}/employment-periods
  Auth: any
  Returns: `[{id, employee_id, period_number, start_date, end_date, departure_reason, departure_notes, rehire_date, rehired_by, status, created_at}]`

---

### Contracts
Base: `/api/contracts` · File: `backend/routers/contracts.py`

ContractResponse: `{id, org_id, employee_id, contract_number, start_date, end_date, duration_months, salary_amount, job_title_on_contract, workstation_site, probation_months, signed_date, employee_signed, employer_signed, notes, status, termination_reason, termination_date, terminated_by, auto_expired, superseded_by, created_at, is_extension, extended_from_id, warning?}`

POST /api/contracts/run-expiry-check
  Auth: any
  Returns: `{expired_count, contracts: [contract_number]}`
  Business rules: active contracts with `end_date < today` (this org) → `expired`, `auto_expired=true`; employee → `inactive`. (Same logic runs for **all orgs** at server startup.)

POST /api/contracts
  Auth: any
  Body: `{employee_id, start_date, duration_months: 3|6, salary_amount, job_title_on_contract?, workstation_site?, probation_months?, signed_date?, employee_signed=false, employer_signed=false, notes?}`
  Returns: 201 ContractResponse (+ `warning` if a previous active contract was superseded)
  Business rules: always `active`; `end_date = start_date + duration_months` (relativedelta); any existing active contract → `expired`, `auto_expired=true`, `termination_reason="Superseded by new contract CON…"`, `superseded_by=new.id`; employee → `active`.

PATCH /api/contracts/{contract_id}
  Auth: any
  Body: `{salary_amount?, notes?}`
  Returns: ContractResponse
  Business rules: only `active` contracts (400 otherwise).

POST /api/contracts/{contract_id}/terminate
  Auth: any
  Body: `{termination_type: "terminated"|"mutual_termination", termination_reason (≥20 chars after trim), termination_date? (default today)}`
  Returns: ContractResponse
  Business rules: only `active` contracts; sets status, reason, date, `terminated_by`; employee → `terminated`.

POST /api/contracts/{contract_id}/renew
  Auth: any
  Body: same as create minus `employee_id` (duration 3|6)
  Returns: 201 ContractResponse (new contract)
  Business rules: source contract must **not** be active (400); creates a new active contract; expires any other currently active contract; employee → `active`.

POST /api/contracts/{contract_id}/extend
  Auth: admin, hr, zone_manager (403 for others incl. director)
  Body: `{extension_months: 1..24, update_salary=false, new_salary? (>0, required if update_salary), notes?}`
  Returns: 201 `{new_contract: ContractResponse, previous_contract: {contract_number, end_date, status}, message}`
  Business rules: only active contracts with an end_date; 400 if the employee has another active contract. New contract: `start_date = old.end_date`, `end_date = start + extension_months`, same job title/workstation, salary unchanged unless `update_salary`, `is_extension=true`, `extended_from_id=old.id`. Old contract → `expired` (`auto_expired=false`, `superseded_by=new.id`). No approval step.

(There is no `GET /api/contracts` — contracts are listed via `GET /api/employees/{id}/contracts`.)

---

### Clients
Base: `/api/clients` · File: `backend/routers/clients.py`

ClientResponse: `{id, org_id, client_id, client_name, contact_person, phone_1, phone_2, email, billing_email, address, status, notes, created_at, updated_at, created_by}`

POST /api/clients
  Auth: any
  Body: `{client_name, contact_person, phone_1, phone_2?, email?, billing_email?, address, status=active, notes?}` (no phone format check on backend; UI checks Tanzanian format)
  Returns: 201 ClientResponse — `client_id` auto `CLT####`.

GET /api/clients
  Auth: any — 🔒 ZM sees clients having ≥1 site in their zones
  Params: `page=1`, `page_size=50 (≤100)`, `search` (name or client_id), `status_filter`
  Returns: `{clients, total, page, page_size, total_pages}` (created_at desc)

GET /api/clients/{client_id}/sites
  Auth: any
  Returns: `{sites: [{id, site_id, site_name, region_name, zone_name, status, contact_person, contact_phone}], summary: {total_sites, active_sites, inactive_sites}}`

GET /api/clients/{client_id} → ClientResponse
PUT /api/clients/{client_id} → Body: any subset → ClientResponse
DELETE /api/clients/{client_id} → `{message}` — **hard delete; the ORM cascade deletes all the client's sites** (and, via DB `ON DELETE CASCADE`, their daily logs and `invoice_sites` rows). `Client.invoices`/`Client.payments` and `Site.allocations` have no delete cascade, so the ORM tries to NULL their NOT NULL FKs → the delete fails with a 500 (IntegrityError) if the client has any invoice, payment, or a site that ever had a guard allocation. No confirmation in the UI.

---

### Sites
Base: `/api/sites` · File: `backend/routers/sites.py`

SiteResponse: all site columns + `client_name`, `region_name`, `zone_name`.

POST /api/sites
  Auth: any
  Body: `{client_id, site_name, region_id?, region?, district?, ward?, address?, contact_person?, contact_phone?, status=active, notes?}`
  Returns: 201 SiteResponse — `site_id` auto `SITE###`; client must exist in org.

GET /api/sites
  Auth: any — 🔒 ZM: sites whose region is in their zones (sites with no region are excluded)
  Params: `page=1`, `page_size=50 (≤100)`, `search` (name or site_id), `client_id`, `status_filter`, `region_id`
  Returns: `{sites, total, page, page_size, total_pages}` (batched client/region/zone enrichment)

GET /api/sites/{site_id} → SiteResponse
PUT /api/sites/{site_id} → Body: any subset (client re-validated) → SiteResponse. Note: `status` can be set to `inactive` here directly, bypassing the approval workflow.
DELETE /api/sites/{site_id} → `{message}` — hard delete. DB cascades delete the site's daily logs and `invoice_sites` (+ items), leaving those invoices' `grand_total` stale. Fails with 500 if the site has any `employee_site_allocations` rows (ORM nulls the NOT NULL `site_id`). No confirmation in the UI.

POST /api/sites/{site_id}/request-deactivation
  Auth: any
  Body: `{reason (≥20 chars)}`
  Returns: SiteResponse
  Business rules: site must be `active` and not already `pending_approval`; sets `deactivation_status=pending_approval`, requester, timestamp, reason; creates a `site_deactivation_request` notification (`requires_action=true`, `action_url=/sites/<id>`) for every active user with role admin/director/manager.

POST /api/sites/{site_id}/approve-deactivation
  Auth: admin, director, manager
  Returns: SiteResponse
  Business rules: must be `pending_approval`; site → `inactive`, `deactivation_status=approved`, approver + timestamp; **ends all open allocations** (end_date today; not-yet-started ones `cancelled`) and releases the guards at this site; notifies requester (`site_deactivation_approved`).

POST /api/sites/{site_id}/reject-deactivation
  Auth: admin, director, manager
  Body: `{reason (≥1 char)}`
  Returns: SiteResponse
  Business rules: must be `pending_approval`; clears all request fields; notifies requester (`site_deactivation_rejected`, message includes reason). The rejection reason is not stored on the site.

POST /api/sites/{site_id}/reactivate
  Auth: admin, director, manager
  Returns: SiteResponse
  Business rules: site must be `inactive`; → `active`, clears all deactivation fields. Guards are not re-allocated.

---

### Zones
Base: `/api/zones` · File: `backend/routers/zones.py`

ZoneResponse: `{id, zone_name, notes, status, created_at, region_count, employee_count, site_count, managers: [{id, employee_id, employee_name, assigned_date, end_date, active}]}`

GET /api/zones
  Auth: any — 🔒 ZM sees only assigned zones
  Params: `status_filter`
  Returns: `[ZoneResponse]` (batched counts; ordered by name)

POST /api/zones — Body `{zone_name, notes?, status=active}` → 201 ZoneResponse
GET /api/zones/{zone_id} → ZoneResponse (not zone-scoped)
PUT /api/zones/{zone_id} — Body any subset (None values ignored) → ZoneResponse
DELETE /api/zones/{zone_id} → `{message}`; 400 "Cannot delete zone with assigned regions".

POST /api/zones/{zone_id}/managers
  Body: `{employee_id, assigned_date, end_date?}`
  Returns: 201 manager object
  Business rules: employee must exist in org and have `job_title == "Zone Manager"` exactly (400 otherwise). Duplicates allowed. **Does not grant user access** (see user zones).

DELETE /api/zones/{zone_id}/managers/{manager_id} → hard delete → `{message}`

---

### Regions
Base: `/api/regions` · File: `backend/routers/regions.py`

RegionResponse: `{id, zone_id, zone_name, region_name, region_code, notes, status, created_at, employee_count, site_count, employees: [{id, employee_id, full_name, job_title}], sites: [{id, site_id, site_name, status}], transfer_history: [{id, from_zone_id, from_zone_name, to_zone_id, to_zone_name, transferred_date, notes, created_at}]}` (lists populated only on detail/update/transfer)

GET /api/regions/test — **Auth: none.** Debug endpoint → `{message: "Regions router is working"}`.
GET /api/regions — Params `zone_id`, `status_filter` → `[RegionResponse]` (not zone-scoped)
POST /api/regions — Body `{zone_id, region_name, region_code?, notes?, status=active}` → 201 (zone must be in org)
GET /api/regions/{region_id} → RegionResponse with lists
PUT /api/regions/{region_id} — Body `{region_name?, region_code?, notes?, status?}` (zone cannot be changed here) → RegionResponse
DELETE /api/regions/{region_id} → 400 if any employees, sites or stores reference it.

`region_code` (POST/PUT): trimmed and uppercased, must be 2–4 letters (400); only admin/director/hr may send it (403); unique per org (409);
409 when changing it after any asset unit or counter uses the old code, or when the new code was ever used as a unit series.
Sending the same code is a no-op. A code cannot be cleared (the endpoint uses `exclude_none`, KI-51).

POST /api/regions/{region_id}/transfer
  Body: `{new_zone_id, notes?}`
  Returns: RegionResponse
  Business rules: target zone must be in org and different (400); writes `region_transfers` row; updates `regions.zone_id`. Employees/sites follow automatically (they reference the region). Historic zone snapshots (allocations, daily logs, payrolls) are not updated.

---

### Allocations
Base: `/api/allocations` · File: `backend/routers/allocations.py`

AllocationResponse: `{id, employee_id, employee_name, guard_no, phone, photo_url, site_id, site_name, zone_id, zone_name, start_date, end_date, status, notes, created_at}`

GET /api/allocations/available-guards
  Auth: admin/director/hr; zone_manager 🔒 (guards in their zones); others 403
  Params: `zone_id`, `region_id`, `search`, `start_date` (default Tanzania today), `end_date` (default open-ended)
  Returns: `[{id, employee_id, guard_no, first_name, last_name, phone_1, region_name, zone_name}]`
  Business rules: exactly the guards `allocate` would accept from `start_date`. With `end_date` (relief-cover search) leave anywhere in the window also excludes the guard.

POST /api/allocations/sites/{site_id}/allocate
  Auth: any; 🔒 non-full-access roles must be assigned to the site's zone (sites without a zone → 403)
  Body: `{employee_id, start_date, notes?}`
  Returns: AllocationResponse
  Business rules: 400 when: site `inactive` or deactivation pending; not an active guard ("Only active guards can be allocated"); an allocation overlaps (starting on another's `end_date` is allowed); leave covers `start_date` (later leave is fine); reserved as a reliever on or after `start_date`. Creates an active allocation with the site's zone snapshot. The employee becomes `allocated` at the site only from `start_date`. No region-match check.

POST /api/allocations/employees/{employee_id}/transfer
  Auth: any; 🔒 non-full-access roles must manage both the source and destination zones
  Body: `{to_site_id, transfer_date, reason}`
  Returns: `{id, employee_id, employee_name, from_site_id, from_site_name, to_site_id, to_site_name, transfer_date, reason, status, created_at}`
  Business rules: needs one active allocation (400 if none; **409 "Allocation data conflict"** if more than one). 400 when: destination not `active`, awaiting deactivation, or the same site; `transfer_date` before the current start; relief cover for the guard's leave is booked at the old site on or after `transfer_date`; the guard is reserved as a reliever. Old allocation ends `transfer_date − 1` (`cancelled` if that is before its start); new active allocation from `transfer_date`; writes `guard_transfers` (`completed`). A future date changes the current site only on that date.

DELETE /api/allocations/sites/{site_id}/allocations/{employee_id}
  Auth: admin/director/hr/zone_manager (🔒 as allocate); others 403
  Params: `end_date?` = last day at the site (default Tanzania today; ≥ start else 400; may be in the future). Same param on the `/api/sites/{site_id}/allocations/{allocation_id}` alias.
  Returns: `{message: "Guard removed from site"}`. 404 if there is no active allocation at this site (employee untouched). Without `end_date`, an allocation that has not started is `cancelled`. The employee is released at once for a past/today date, otherwise after `end_date`.

GET /api/allocations/sites/{site_id}/guards → `[AllocationResponse]` guards at the site today, including one with a scheduled last day and excluding one who has not started (start_date asc). `include_upcoming=true` also lists active allocations that start later (ignored for site managers)
GET /api/allocations/employees/{employee_id}/history → `[AllocationResponse]` all allocations (start_date desc)
GET /api/allocations/employees/{employee_id}/transfers → `[TransferResponse]` (transfer_date desc)
GET /api/allocations/zones/{zone_id}/overview → `[{site_id, site_name, client_name, allocated_count, guards: [AllocationResponse]}]` for all sites in the zone's regions.

---

### Daily Logs
Base: `/api/daily-logs` · File: `backend/routers/daily_logs.py`

DailyLogSummary: `{id, site_id, site_name, zone_id, zone_name, log_date, submission_time, overall_status, log_status, morning_submitted, evening_submitted, submitted_by_name, present_count, total_guards, incident_count}`.
DailyLogDetail: Summary + `{notes, morning_submitted_at, evening_submitted_at, attendance: [{id, employee_id, employee_name, guard_no, shift_assignment, morning_status, evening_status, morning_notes, evening_notes}], incidents: [{id, incident_type, description, severity, reported_by}], morning_summary, evening_summary, message}` where each summary = `{present, absent, late, left_early, na, total}`.

GET /api/daily-logs/check
  Auth: any; 🔒 `authorize_site` (site in org, not inactive, ZM must own the site's zone)
  Params: `site_id` (required), `log_date` (required)
  Returns: DailyLogDetail or `null`

POST /api/daily-logs
  Auth: any; 🔒 `authorize_site`
  Body: `{site_id, log_date, overall_status="normal", notes?, shift_being_submitted: "morning"|"evening", attendance: [{employee_id, shift_assignment="both" (morning|evening|both), morning_status="present", evening_status="present" (present|absent|late|left_early|na), morning_notes?, evening_notes?}], incidents: [{incident_type, description, severity="low", reported_by?}]}`
  Returns: 201 DailyLogDetail (`message: "Log exists, updating..."` when upserting)
  Business rules: **upsert** on (org, site, log_date). If `attendance` is empty, all guards with an active allocation at the site are used with default statuses. Every attendance employee must exist in org (400). Shift assignment is frozen once either shift has been submitted. Statuses for the non-assigned shift are forced to `na`. Submitting one shift also fills the other shift's statuses if that shift hasn't been submitted yet. Sets `<shift>_submitted=true` + timestamp; recomputes `log_status` (complete | morning_only | evening_only | incomplete). Incidents are de-duplicated by (type, description). Re-submitting an already submitted shift is allowed by the API (the UI disables it).

GET /api/daily-logs
  Auth: any; 🔒 ZM limited to `daily_logs.zone_id` in their zones
  Params: `zone_id`, `site_id`, `log_date`, `date_from`, `date_to`, `log_status` (`pending` = anything not complete), `page=1` (>=1), `limit=25` (1-50), `all_dates=false`
  Returns: `{data: [DailyLogSummary + {region_name, guard_count, morning_present, evening_present}], total, page, total_pages}` ordered by `log_date DESC, id DESC` (stable pagination). `total` counts all matching logs; an empty result has `total_pages=0`. An out-of-range page returns empty `data` with the correct total.
  Business rules: if no `log_date`, `date_from`, or `date_to` is supplied, defaults to `log_date >= today - 30 days` (Tanzania, UTC+3). Set `all_dates=true` to suppress this default; explicit date filters still apply. The page defaults to this range, displays "Showing last 30 days", and clearing dates requests all dates with pagination retained.
  Performance: one count query plus one joined summary query, with an additional zone-assignment lookup for scoped users. Apply pagination before joins; aggregate attendance and incidents independently to avoid multiplying counts when a log has multiple incidents. No attendance or incident records are loaded by list endpoints. `guard_count = total_guards`; `present_count = morning_present + evening_present`, preserving existing two-shift semantics. Zone filtering and labels use the log's historical `zone_id`, including after region transfers.
  Frontend caching: `staleTime: 60000`, `refetchOnWindowFocus: false`, `refetchOnMount: true`, and React Query v5 `placeholderData: keepPreviousData`. Initial loading displays 10 shadcn skeleton cards matching the list layout.

GET /api/daily-logs/sites/{site_id}
  Params: `date_from`, `date_to` -> `[DailyLogSummary]`. Preserves the full-history array contract with no implicit date range for the site detail page; uses the same joined aggregate query without loading child records.

GET /api/daily-logs/{log_id}
  Auth: any; 🔒 403 if ZM and log's zone not assigned
  Returns: DailyLogDetail

---

### Payroll
Base: `/api/payroll` (singular) · File: `backend/routers/payrolls.py`

PayrollResponse: `{id, org_id, payroll_id, payroll_month, employee_id, employee_name, employee_code, zone_id, zone_name, base_salary, allowances, deductions, overtime, net_pay, status, notes, created_at, updated_at, created_by}`

POST /api/payroll
  Body: `{payroll_month: "YYYY-MM", employee_id, zone_id?, base_salary, allowances=0, deductions=0, overtime=0, status=draft, notes?}`
  Returns: 201 PayrollResponse
  Business rules: employee in org; one payroll per employee per month (400 + DB unique constraint); `payroll_id` auto `PAY####`; `net_pay = base + allowances + overtime − deductions`.

GET /api/payroll
  Params: `page=1`, `page_size=50 (≤100)`, `month`, `status_filter`, `zone_id`
  Returns: `{payrolls, total, page, page_size, total_pages}` (month desc, created desc; N+1 employee/zone lookups)

GET /api/payroll/{payroll_id} → PayrollResponse (zone_name not populated)
PUT /api/payroll/{payroll_id} — Body `{base_salary?, allowances?, deductions?, overtime?, status?, notes?}` → recomputes net_pay. Any status (including `paid`) can be edited; no transition validation.
DELETE /api/payroll/{payroll_id} → only `draft` (400 otherwise).

POST /api/payroll/bulk
  Body: `{payroll_month, status=draft, entries: [{employee_id, base_salary, allowances=0, deductions=0, overtime=0, notes?}]}`
  Returns: `{created, skipped, errors: [str]}`
  Business rules: skips unknown employees and existing (employee, month) rows. `zone_id` is not set. Known bug: all entries in one call get the same `payroll_id` (see KNOWN_ISSUES).

---

### Invoices & Payments
Base: `/api/invoices` · File: `backend/routers/invoices.py`

InvoiceResponse: `{id, org_id, invoice_id, client_id, client_name, client_address, client_email, issue_date, due_date, status, notes, grand_total, sites: [{id, invoice_id, site_id, site_name, subtotal, items: [{id, invoice_site_id, item_type, description, quantity, rate, amount}]}], created_at, updated_at, created_by}`

GET /api/invoices
  Params: `page=1`, `page_size=50 (≤100)`, `client_id`, `status_filter`, `month` (YYYY-MM, prefix match on issue_date string)
  Returns: `{invoices: [{id, org_id, invoice_id, client_id, client_name, issue_date, due_date, status, grand_total, created_at}], total, page, page_size, total_pages}`

POST /api/invoices
  Body: `{client_id, issue_date: "YYYY-MM-DD", due_date: "YYYY-MM-DD", status=draft, notes?, sites: [{site_id, items: [{item_type: guard|asset, description, quantity, rate}]}]}`
  Returns: 201 InvoiceResponse
  Business rules: client and each site must be in org (sites are not checked to belong to the client); `invoice_id` auto `INV####`; `amount = round(qty × rate, 2)`; site subtotal and grand_total computed server-side. No tax/VAT.

GET /api/invoices/{invoice_id} → InvoiceResponse

PUT /api/invoices/{invoice_id}
  Body: `{issue_date?, due_date?, status?, notes?, sites?}` — if `sites` is provided all existing sites/items are deleted and recreated and grand_total recomputed.
  Business rules: allowed in any status (no lock after sent/paid).

PUT /api/invoices/{invoice_id}/status — Body `{status}` → InvoiceResponse. No transition validation (UI offers draft→sent, sent→paid/overdue, overdue→paid).
DELETE /api/invoices/{invoice_id} → only `draft` (400 otherwise).

POST /api/invoices/payments
  Body: `{client_id, amount, payment_date (datetime), payment_method, reference_number?, notes?, invoice_allocations: [{invoice_id, amount}]}`
  Returns: 201 `{id, org_id, client_id, amount, payment_date, payment_method, reference_number, status, notes, created_at}`
  Business rules: payment always `completed`; each allocated invoice must be in org. Allocation totals are not validated and invoice status is **not** updated.

GET /api/invoices/payments
  Params: `client_id`
  Returns: `[Payment]`
  **Broken**: declared after `GET /{invoice_id}`, so the literal `payments` is matched as `invoice_id` and fails UUID validation → 422. No UI uses it.

---

### Asset Types
Base: `/api/asset-types` · File: `backend/routers/asset_types.py`

GET /api/asset-types → `[{id, org_id, type_name, description, is_custom, status, created_at}]` (predefined first, then by name)
POST /api/asset-types — Body `{type_name, description?}` → 201 (`is_custom=true`, `status=active`)
PATCH /api/asset-types/{type_id} — Body `{type_name?, description?, status?}`
DELETE /api/asset-types/{type_id} → 400 if any inventory item uses it.

### Store
Base: `/api/store` · File: `backend/routers/store.py`

GET /api/store → `{id, org_id, store_name, location, address, manager_id, manager_name, phone, notes, status, created_at, total_item_types, total_units, total_issued, total_value, lost_units, absconded_units}` (404 "Store not found" if not seeded). Totals over **active bulk items** (count fields) **plus the individually tracked units whose `store_id` is this store**: `total_units`/`total_value` add units in `in_store`, `issued` or `damaged` (the same statuses as an item's derived `current_count`), `total_issued` adds `issued` units, `total_item_types` adds the individual items that have such units here. `lost_units` / `absconded_units` are shown separately and are **not** added. Units are included only for admin/director/hr, and for a zone manager only when this store is in their zones (the legacy endpoint returns the oldest store, which is often the central one: then bulk figures only).
PATCH /api/store — Body `{store_name?, location?, address?, manager_id?, phone?, notes?, status?}` → same shape.
Legacy singleton: both operate on the **oldest** store of the org (`ORDER BY created_at, id`). Prefer `/api/stores` below.

### Stores (one per region + optional central)
Base: `/api/stores` · File: `backend/routers/stores.py` · Auth: admin/director/hr read+write, zone_manager read-only (🔒), site_manager 403.

StoreOut: `{id, org_id, store_name, region_id, region_name, region_code, zone_id, manager_id, manager_name, location, address, phone, notes, status, unit_count, owned_unit_count, issued_unit_count, lost_unit_count, absconded_unit_count, unit_value, created_at}` — `unit_count` is every unit row (written-off included); `owned_unit_count` = in_store + issued + damaged (as an item's `current_count`), `unit_value` values those (unit cost, else item cost); lost/absconded are separate counters.

GET /api/stores — Params `status_filter?`, `region_id?` → `[StoreOut]`. Zone managers get only stores whose region is in their zones (the central store, which has no region, is never returned); no zones → `[]`.
POST /api/stores — Body `{store_name, region_id?, manager_id?, location?, address?, phone?, notes?}` → 201. 404 unknown region/manager; 409 if the region already has a store, or if `region_id` is null and a central store exists.
GET /api/stores/{store_id} → StoreOut (403 outside the zone manager's zones, 404 other org).
PATCH /api/stores/{store_id} — Body any of the create fields plus `status` (`active|inactive`); `region_id: null` makes it the central store. 409 when changing `region_id` while the store holds units, or when the target region/central slot is taken. No DELETE (use `status`).

### Inventory
Base: `/api/inventory` · File: `backend/routers/inventory.py`

ItemResponse: `{id, org_id, store_id, asset_type_id, asset_type_name, item_name, description, unit_cost, current_count, issued_count, available_count, written_off_count, total_value, notes, status, short_code, tracking_mode, created_at, unit_counts, registered_count}` (`unit_counts`/`registered_count` are null for bulk items)

Individual tracking (`tracking_mode`): `bulk` (default, count-based, unchanged) or `individual` (units in `asset_units`). For individual items every
number in ItemResponse is **derived from unit statuses on each read** (the stored count columns stay 0 and are never written):
`unit_counts` = `{in_store, issued, damaged, lost, absconded, written_off}` (always all six keys), `registered_count` = every unit row = `sum(unit_counts)`,
`current_count` = in_store + issued + damaged, `issued_count` = issued, `available_count` = in_store, `written_off_count` = written_off, and `total_value`
covers the same statuses as `current_count` (per unit `unit_cost`, falling back to the item's `unit_cost`). **lost and absconded are in neither
`current_count` nor `written_off_count`**; show them as their own tiles. Org-wide, not zone-scoped (like the rest of `/inventory`).
Store totals (`GET /store`, `/stores`), the dashboard counter, the issuances summary and the asset reconciliation report now include units (closed KI-49 / KI-52 on the backend). `receive`, `write-off`, `adjust`, `POST /issuances`,
`POST /issuances/{id}/return` and `POST /employees/{id}/assets/issue` return **409** "tracked individually" for individual items; issue them by unit
code with `POST /asset-units/issue`.

GET /api/inventory — Params `asset_type_id`, `status_filter` → `{items: [ItemResponse], total}` (not paginated)
POST /api/inventory — Body `{asset_type_id, item_name, description?, unit_cost?, initial_count=0, notes?, short_code?, tracking_mode="bulk", store_id?}` → 201; `store_id` defaults to the org's oldest store (404 "Store not configured" if none); `initial_count>0` writes a `receive` transaction ("Initial stock"). `short_code` is trimmed/uppercased, 2–4 letters (400), unique per org (409); `individual` requires a short code and `initial_count = 0` (400). Sending `short_code` or `individual` needs admin/director/hr (403).
GET /api/inventory/{item_id} → ItemResponse
PATCH /api/inventory/{item_id} — Body `{item_name?, description?, unit_cost?, notes?, status?, short_code?, tracking_mode?}` (counts cannot be edited here). `short_code`/`tracking_mode` need admin/director/hr. 409 when: switching to `individual` with stock, issued units, any issuance history, or no short code; switching back to `bulk`, or changing `short_code`, once units exist; duplicate short code.
DELETE /api/inventory/{item_id} → 400 unless `current_count == 0 and issued_count == 0`, and 400 if the item has registered units.

POST /api/inventory/{item_id}/receive
  Body: `{quantity>0, unit_cost?, transaction_date, supplier?, notes?}`
  Business rules: `current_count += quantity`; optionally overwrites unit_cost; `receive` transaction (reference_type `supplier`).

POST /api/inventory/{item_id}/write-off
  Body: `{quantity>0, reason (damaged|lost|expired|obsolete|other), reason_details, write_off_date, reference_issuance_id?, approved_by?}`
  Business rules: quantity ≤ available (current − issued); `current_count -= q`, `written_off_count += q`; if `reference_issuance_id` points at an `active` issuance, it is marked `lost` and `issued_count` is reduced by its full `quantity_issued`; writes register row + `write_off` transaction.

POST /api/inventory/{item_id}/adjust
  Body: `{quantity>0, direction: in|out, reason, notes?}`
  Business rules: `out` limited to available; `adjustment` transaction dated today.

GET /api/inventory/{item_id}/transactions → `[{id, item_id, transaction_type, quantity, direction, reference_type, reference_name, transaction_date, notes, created_at}]`
GET /api/inventory/{item_id}/issuances — Params `status_filter` → list of issuance dicts.

### Asset Units (individually tracked)
Base: `/api/asset-units` · File: `backend/routers/asset_units.py` (DB operations in `utils/asset_unit_ops.py`) · Auth: admin/director/hr read+write; zone_manager reads units of stores in their zones (central store units hidden) and, since Phase 2, **issues and returns** (🔒 below); site_manager 403 everywhere; other org 404. Static paths (`/register`, `/issue`, `/return`, `/abscond`, `/lookup`, `/summary`, `/labels`, `/by-code/{code}`) precede `/{unit_id}`.

UnitOut: `{id, org_id, item_id, item_name, short_code, store_id, store_name, series_region_code, unit_code, serial_no, status, condition, holder_type, holder_id, holder_name, issue_date, size, manufacturer_serial, purchase_date, unit_cost, replaces_unit_id, generation, created_at, events: [{id, event_type, event_date, condition, cross_region, from_status, to_status, holder_type, holder_id, holder_name, store_id, store_name, actor_id, actor_name, notes, created_at}], replaces_chain: [{id, generation, status, created_at}], replaced_by: {id, generation, status, created_at}|null}` (`events`, `replaces_chain` and `replaced_by` only on detail, by-code, replace and write-off responses). `replaces_chain` = the earlier generations of the same code, oldest first; `replaced_by` = the next generation. Both only list generations in stores the caller may see (a zone manager does not see a replacement that landed in another zone). Event `holder_name`/`store_name` are looked up now (null when the employee/site no longer exists). `event_type`: registered | replacement_registered | replaced | issued | returned | marked_lost | absconded | recovered | written_off. `event_date` is the business date the client sent; `condition` is the exact return condition; `cross_region` is set on `issued`.

POST /api/asset-units/register
  Body: `{item_id, store_id, quantity (1..500), series_region_code?, condition="good" (good|fair|poor), size?, unit_cost?, purchase_date?, manufacturer_serials? (one per unit), notes?}`
  Returns: 201 `{units: [UnitOut], codes: ["RIF-DSM-0001", …]}` — N units, N `registered` events and the counter update in **one transaction**.
  Rules: item must be `individual`, active, with a short code (409); store active (409). Series = the store's region code (409 if the region has no code; 400 if `series_region_code` disagrees). A regionless (central) store requires `series_region_code`, which must match an existing region code (400). Serials are allocated atomically (`asset_unit_counters`), so concurrent registrations never collide. Count fields are not touched. Codes grow to five digits after 9999.

POST /api/asset-units/issue
  Auth: admin, director, hr, zone_manager (🔒 ZM: guard in their zones, unit's store in their zones; sites are admin/director/hr only → 403). site_manager 403.
  Body: `{holder_type: employee|site, holder_id, unit_codes: [str] (1..500, case-insensitive, no duplicates), issue_date, issue_condition?, notes?}` — `issue_date` is the client's **local** date and is required (no UTC default, KI-19); more than one day ahead of the server's UTC date → 400.
  Returns: 201 `{units: [UnitOut], codes, cross_region_codes}`
  Rules: **all or nothing in one transaction.** Rows are locked `FOR UPDATE ORDER BY id`, so two concurrent issues of the same unit → exactly one 201, the other 409. Unknown codes (and, for a ZM, codes of stores outside their zones) → 404 naming them; units not `in_store` → 409 naming every offending code with its status. Holder: employee must be `active`/`rehired` (400); site must exist. Sets `status=issued`, holder, `issue_date`, writes an `issued` event with the issuing store (the unit's own `store_id`) and `cross_region`. Cross-region issuing is never blocked: `cross_region` = the unit's store region and the holder's region are both known and differ (a regionless central store or holder is never cross-region). Count fields and `inventory_issuances` are not touched.

POST /api/asset-units/return
  Auth: admin, director, hr, zone_manager (🔒 ZM: only `issued` units held by guards in their zones, receiving store in their zones; never site-held units; never recovery). site_manager 403.
  Body: `{returns: [{unit_id | unit_code (exactly one), condition: good|fair|poor|damaged|lost, notes?}], return_date, receiving_store_id?}` — `return_date` is the client's local date, required; not in the future and **not before the unit's `issue_date`** (400).
  Returns: `{units: [UnitOut], codes}`
  Mapping: good → `in_store` (condition good), fair → `in_store` (fair), poor → `damaged` (condition poor), damaged → `damaged` (condition poor; the event keeps `damaged`), lost → `lost`. The unit's `store_id` becomes the receiving store (default: the holder's region store, else the unit's current store); a `lost` unit keeps its store. Holder is cleared (the event keeps the snapshot); `issue_date` is cleared except for `lost`. Event: `returned` (or `marked_lost`) with `condition` and `event_date`.
  **Recovery:** `lost` and `absconded` units may also be returned here by admin/director/hr only (403 otherwise, checked before any write): same mapping except `lost` is 400, event type `recovered`. Other statuses → 409. All or nothing.

POST /api/asset-units/abscond
  Auth: admin, director, hr only (zone_manager and site_manager 403 before any write)
  Body: `{unit_codes: [str], absconded_date, notes?}` → `{units, codes}`
  Rules: units must be `issued` (409); date rules as for returns. Sets `absconded`, **keeps the holder and `issue_date`** for the record, writes an `absconded` event. Count fields untouched. Bulk-return and offboard use the same operation.

POST /api/asset-units/lookup
  Auth: admin, director, hr, zone_manager (site_manager 403); read-only, no locks
  Body: `{unit_codes: [str]}` → `[{unit_code, found, issuable, unit_id, status, item_name, size, store_id, store_name}]` — preview typed/pasted/range-expanded codes before issuing. A ZM does not see units of other zones (`found=false`).

GET /api/asset-units/summary — Params `item_id?` → `{rows: [{store_id, store_name, region_code, status, count}], totals_by_status: {status: n}, total}` (grouped by store and status, scoped like the list).
GET /api/asset-units — Params `item_id`, `store_id`, `status_filter`, `holder_type`, `holder_id`, `search` (unit code or manufacturer serial), `page=1`, `page_size=50` (≤100) → `{asset_units: [UnitOut], total, page, page_size, total_pages}`
GET /api/asset-units/by-code/{unit_code} → UnitOut detail (case-insensitive) — the newest generation of that code the caller may see. A zone manager gets **404** (not 403) for a unit outside their zones so the search box does not reveal it; other org 404; site_manager 403.
GET /api/asset-units/labels — Params `item_id?`, `store_id?`, `status_filter?`, `search?`, `series_region_code?`, `serial_from?`, `serial_to?` (≥1; `serial_from > serial_to` → 400; a bad series code → 400) → `{labels: [{unit_id, unit_code, item_id, item_name, short_code, size, status, store_name}], total, limit: 500, truncated}`. Read-only feed for label printing: a code range is `item_id + series_region_code + serial_from..serial_to`. Written-off units are left out unless `status_filter=written_off`. Ordered by item short code, series, serial. **Capped at 500 rows**: when `total > 500`, `truncated=true` and only the first 500 come back, so the client must warn "narrow the selection". Same scope as the list; printing labels writes no history.
GET /api/asset-units/{unit_id} → UnitOut with events and the replacement chain (403 outside zone, 404 other org).

POST /api/asset-units/{unit_id}/write-off
  Auth: admin/director/hr
  Body: `{reason}` — at least 10 characters after trimming (400).
  Rules: allowed from `in_store`, `damaged`, `lost` and `absconded`. An `issued` unit is refused (409): return it, or mark it lost/absconded, first. `written_off` → 409. Sets `written_off`, clears the holder and `issue_date` (the `written_off` event keeps the holder snapshot); does **not** touch count fields.

POST /api/asset-units/{unit_id}/replace
  Body: `{store_id?, condition="good", size?, manufacturer_serial?, unit_cost?, purchase_date?, notes?}` (size defaults to the old unit's)
  Returns: 201 UnitOut — a new unit with the **exact same `unit_code`**, `generation + 1`, `replaces_unit_id` = the old unit, status `in_store`; the counter is not touched.
  Rules: 409 unless the old unit is `written_off`, the newest generation and not already replaced; the old unit gets a `replaced` event.

### Issuances
Base: `/api/issuances` · File: `backend/routers/issuances.py`

IssuanceResponse: `{id, org_id, item_id, item_name, asset_type_name, issued_to_type, issued_to_id, issued_to_name, quantity_issued, quantity_returned, issue_date, expected_return_date, actual_return_date, issue_condition, return_condition, issued_by, return_received_by, status, notes, created_at, is_overdue}` (`is_overdue` only when `status == active` and past expected date)

POST /api/issuances
  Auth: any; zone_manager → only `issued_to_type=employee` and employee's region in their zones (403)
  Body: `{item_id, issued_to_type: employee|site, issued_to_id, quantity>0, issue_date, expected_return_date?, issue_condition, issued_by?, notes?}`
  Business rules: quantity ≤ available; employee must be active/rehired; recipient name snapshotted; `issued_count += q`; `issue` transaction. (The UI now only uses this for site issuance; employee issuance goes through `/employees/{id}/assets/issue`.)

POST /api/issuances/{issuance_id}/return
  Body: `{quantity_returned (1..outstanding), return_condition, actual_return_date? (default today), return_received_by?, notes?}`
  Business rules: 400 if already `fully_returned`/`lost`; updates `status` (partially_/fully_returned) — **does not update `return_status`**; `issued_count -= q`; `return` transaction.

GET /api/issuances → `{data: [IssuanceResponse], total, summary}`
GET /api/issuances/paginated → `{issuances: [IssuanceResponse], total, summary, page, page_size, total_pages}`
  Shared params: `zone_id`, `region_id`, `asset_type_id`, `item_id` (UUIDs),
  `issued_to_type=employee|site|all` (default all),
  `return_status=active|returned|all|lost|absconded` (default all),
  `date_from`, `date_to` (inclusive issue dates, YYYY-MM-DD), and legacy `status_filter`.
  Pagination params: `page=1`, `page_size=50` (maximum 100).
  Invalid UUID/date/enum values → 422; reversed date range → 400.
  Geography: employee.region_id or site.region_id → regions → zones. Both geographic
  filters intersect, so selecting a region narrows the zone. Every join is tenant-scoped.
  Auth: assigned-zone scope via get_zone_ids_for_user; admin/director/hr have full access.
  Empty assigned-zone sets return no rows; recipients without geography are excluded from scoped lists.
  List rows additionally include nullable `zone_name`, `region_name`.
  Active means quantity_returned < quantity_issued, excluding lost/absconded; Returned means
  quantity_returned >= quantity_issued, excluding lost/absconded. Lost excludes Absconded.
  Legacy status_filter filters stored status exactly and intersects other filters.
  Summary: `{total_issued: int, total_returned: int, total_outstanding: int,
  total_value_outstanding: decimal, unit_outstanding: int, unit_value_outstanding: decimal}` across ALL matching rows before pagination.
  **Units:** `total_outstanding` and `total_value_outstanding` include individually tracked units (they are not rows in
  `inventory_issuances`); `unit_outstanding` / `unit_value_outstanding` are that part on its own. `total_issued` / `total_returned`
  stay issuance-row counts only. Units follow the same filters: `issued_to_type` (holder type), `item_id`, `asset_type_id`, issue-date
  range, and the holder's zone/region (a zone manager only gets units held in their zones). `return_status` picks the unit status:
  active/all → `issued`, `returned` → none, `lost` → `lost` (placed by the unit's store zone, the holder is cleared), `absconded` →
  `absconded`. A legacy `status_filter` other than `active`/`all` hides units. Value = unit cost, else the item's cost, else 0.
  The `data`/`issuances` rows are unchanged (units are listed from `/asset-units`).
  Totals are units, while `total` counts records. Outstanding = max(issued - returned, 0)
  per row, including lost/absconded quantities when those rows match, following quantity-based
  outstanding rules. Value = outstanding × current inventory unit cost (null cost = 0),
  using two-decimal costs; decimal values serialize as strings. Empty totals are zero.
  Existing issuanceService.list consumers still receive an array; listWithSummary exposes the envelope.
  Create and return behavior is unchanged.
  Verification (2026-09-29): 41 in-process HTTP checks against the configured PostgreSQL
  database passed across 2,471 issuances, 5 zones, and 9 regions. Checked geographic,
  recipient, asset-type, status and date filters; summary totals; pagination; invalid inputs;
  assigned/empty zone-manager scopes and admin/director/hr access. Employee and site
  create/partial-return/full-return/duplicate-return checks passed inside a rolled-back
  transaction; stock counts restored and test issuance records confirmed absent afterward.
  Browser component checks with fixture API responses passed for dropdowns, dependent regions,
  rapid consecutive filter changes, outgoing parameters, dates, reload persistence, clear/reset,
  status/recipient intersections, summary cards and geographic columns, with no page errors.


### Guard Kit
Base: `/api/guard-kit` · File: `backend/routers/guard_kit.py`

GET /api/guard-kit → `[{id, org_id, item_id, item_name, asset_type_name, available_count, is_required, notes, created_at}]` (required first)
POST /api/guard-kit — Auth: admin, director, hr — Body `{item_id, is_required=true, notes?}` → 201; 400 if item already in kit.
PATCH /api/guard-kit/{kit_item_id} — Auth: admin, director, hr — Body `{is_required?, notes?}`
DELETE /api/guard-kit/{kit_item_id} — Auth: admin, director

### Write-off Register
Base: `/api/write-offs` · File: `backend/routers/write_offs.py`

GET /api/write-offs
  Params: `item_id`, `reason`, `date_from`, `date_to`
  Returns: `{write_offs: [{id, item_id, item_name, asset_type_name, quantity, unit_cost, value, write_off_date, reason, reason_details, reference_issuance_id, created_at}], total, total_value}` (values use the item's **current** unit_cost)

---

### Reports
Base: `/api/reports` · File: `backend/routers/reports.py`

GET /api/reports/contract-expiry
  Auth: any (not zone-scoped)
  Returns: `{within_7_days, within_30_days}` — active contracts with `today ≤ end_date ≤ today+N`.

POST /api/reports/employees
  Auth: any; 🔒 ZM: intersection of requested `zone_ids` with assigned zones
  Body: `{filters: {zone_ids[], region_ids[], site_ids[] (current site), client_ids[] (current site's client), employment_status[], availability_status[], contract_status[] (incl. "no_contract"), contract_expiry_within_days?, has_disciplinary?, has_assets_issued?}, fields: {basic=true, employment=true, bank_details, next_of_kin, references, contract, assets_issued, phone_numbers}, preview=false}`
  Returns: `{employees: [row dict with selected field groups], total_count, returned_count, is_preview}` — preview limits to 10 rows. Sorted by first/last name.

POST /api/reports/employee-assets
  Auth: admin/director/hr/zone_manager (`READ_ROLES`); any other role (site_manager) → 403 for the whole endpoint, checked first;
  assigned-zone scope via get_zone_ids_for_user. Admin/director/hr have full access.
  Body: `{zone_id?: uuid, region_id?: uuid, item_ids: uuid[] (min 1), format: "json"|"csv" = "json"}`.
  A zone or region is required. Region-only requests derive the zone; a supplied region must belong
  to the supplied zone (400 otherwise). Zone/region outside assigned zones → 403, including users
  with no assigned zones. Unknown/cross-organization zone, region, or item → 404. Invalid inputs → 422.
  Duplicate item IDs are deduplicated, preserving order.
  Uses live `inventory_issuances`, not the dropped `asset_issuances` table. Includes every active/rehired
  employee in scope, even without assets, plus employees in any other employment status who hold at
  least one outstanding asset (whether selected or not). Outstanding employee-type issuances require positive remaining quantity,
  status active/partially_returned, return_status not fully_returned/lost/absconded, and absconded=false.
  All queries/joins are organization-scoped. Region narrows the zone; current site is optional.
  Multiple qualifying issuances per employee/item are summed; issue_date is the earliest qualifying date.
  Returned quantities are subtracted (null treated as zero), preventing stale return_status from including
  fully returned issuances. Site-type and lost/absconded holdings are excluded. Non-selected items
  qualify non-active employees for inclusion but do not contribute to selected-item cells or totals.
  Non-active employees without outstanding assets are excluded.
  **Individually tracked items (Phase 3, read from `asset_units`; units are never in `inventory_issuances`):** for such an item an
  employee's cell lists the unit codes held: `{item_name, has_asset, quantity (= number of units), unit_codes: [{code, size|null}] (sorted),
  issue_date (earliest)}`; only `issued` units of **active/rehired** employees count there (an absconded or lost unit is not "held").
  Bulk items keep the old cell shape (no `unit_codes`). Three unit sections, all limited to the selected items, zone/region and org:
  1. `employees[].assets` — held units, grouped by the employee's zone.
  2. `former_employee_units` — **issued** units whose holder is an employee who is NOT active/rehired (resigned, terminated, absconded,
     inactive…), by the holder's zone/region. Such an employee is not listed in `employees` for units (only if they also hold a bulk item):
     `[{employee_id, employee_code, guard_no, first_name, last_name, phone_1, employment_status, region_name, zone_name,
     units: [{unit_id, unit_code, item_id, item_name, size, issue_date}]}]`.
  3. `lost_absconded_units` — `[{unit_id, unit_code, item_id, item_name, size, status: lost|absconded, holder_type, holder_name,
     store_name, region_name, zone_name, issue_date, event_date}]`. **Absconded** units are placed by the holder's zone (the holder is kept);
     **lost** units have no holder, so they are placed by their **store's** zone (a lost unit in the central store appears in no zone's report).
     `event_date` = the date on the latest `absconded` / `marked_lost` event.
  A unit held by an in-zone guard shows up even when its store is in another zone (placement is by the holder, so a zone manager reconciles
  their own guards completely); the unit pages stay store-scoped. Sites holding units are not part of this employee report.
  JSON: `{filters_used: {zone_name, region_name|null, items: [{item_id, item_name}]},
    summary: {total_employees, per_item: [{item_id, item_name, tracking_mode: bulk|individual, employees_with_item, total_outstanding_qty,
      former_employee_units, lost_units, absconded_units}]},
    employees: [{employee_id (UUID), employee_code, guard_no, first_name, last_name, phone_1,
      region_id, region_name, zone_id, zone_name, site_name,
      assets: {item_uuid: {item_name, has_asset, quantity, issue_date|null, unit_codes? (individual items only)}},
      assets_held_count, assets_missing_count}],
    former_employee_units: [...], lost_absconded_units: [...]}`.
  (The three per-item counters are 0 for bulk items.)
  Every selected item appears in each employee's assets map; missing means false/0/null. Summary uses
  exactly the returned holdings, counts distinct employees per item, and includes zero-count selections.
  API/CSV/UI/print order: employees holding none of the selected items last across all regions;
  within each section, region then held count descending then last name. Held/missing count distinct
  selected items, not units. Active employees without assets receive false/0/null for every selected item.
  CSV: UTF-8 with BOM; columns Guard No, Name, Phone, Region, Zone, Site, one column per selected
  item, Total Held, Total Missing. Item cells are "Yes - N" or "No"; for individual items "Yes - N: CODE (size), CODE". After the
  employee rows, a blank row and a titled block "Issued to former employees" (Guard No, Name, Phone, Employment status, Region, Zone,
  Unit codes) and "Lost and absconded units" (Unit code, Item, Size, Status, Holder, Store, Region, Zone, Date) are appended **only when
  they have rows**, so reports without individual items keep the old CSV. Spreadsheet formulas in text cells
  are neutralized (also in the new blocks). Attachment filename: `reconciliation-{zone}-{date}.csv`.
  UI: Asset Reconciliation tab on the existing employee report page; searchable zone/region controls,
  grouped inventory checkboxes, group Select All, Select Kit Items, JSON results, CSV download and
  isolated landscape print window with company header, summary, full table and page counters.
  URL persistence: `zone_id`, `region_id`, comma-separated `selected_items` via useFilterState.
  Existing employee report handler and component remain unchanged.
  Verification (2026-09-29): eight isolated HTTP tests passed, including active employees without assets,
  non-active employees with selected/unselected assets, exclusion of non-active employees without assets,
  and zero-holding rows at the bottom in JSON/CSV. Prior verification: seven live JSON/CSV comparisons
  matched independent SQL across all five populated zones, a selected region and assigned-zone scope.
  Out-of-zone and unassigned-zone requests were rejected. Browser fixture checks passed for selection,
  persistence, missing/held cells, ordering, totals, CSV, print, region narrowing, empty state, kit shortcut
  and the preserved employee tab. Generated print PDF has landscape dimensions. Production build passed.


---

### Notifications
Base: `/api/notifications` · File: `backend/routers/notifications.py` — always scoped to the calling user (`user_id = sub`).

GET /api/notifications — Params `unread` (true/false), `requires_action` → last **20** notifications, newest first: `[{id, org_id, user_id, type, title, message, reference_type, reference_id, action_url, is_read, requires_action, created_at}]`
GET /api/notifications/unread-count → `{count}`
PATCH /api/notifications/{notification_id}/read → notification
PATCH /api/notifications/read-all → `{message, count}`

Notifications are created only by the site-deactivation workflow (see Sites).

### Files
Base: `/api/files` · File: `backend/routers/files.py`

GET /api/files/signed-url
  Auth: any
  Params: `path` (GCS object path, required), `type=view|download`, `filename?`
  Returns: `{url, expires_in: 3600}`
  Business rules: path must match an `employee_documents.gcs_path` or `employees.photo_path` in the caller's org (403 otherwise); 500 if signing fails.

---

### Dead router (not registered)

`backend/routers/assets.py` (`/assets`, 8 endpoints: CRUD + issue/return for the legacy `assets`
table) is **not included** in `server.py`, and its tables were dropped. `frontend/src/services/assetService.js`,
`pages/AssetList.js` and `pages/AssetDetail.js` still reference it but are unreachable.

## Site manager access and assignments (2026-11-03)

The `site_manager` role has a deny-by-default API dependency (`middleware/permissions.py`), in addition to explicit scoped list queries. Allowed reads: assigned sites, their clients, current active/rehired staff and employee subresources, scoped daily logs and events, site guard rosters, own notifications and organization branding. Allowed writes: daily-log submission, event creation and own notification read state. All employee/site/client/contract/allocation writes and financial/settings/report modules return 403. `/stores`, `/asset-units`, `/inventory` and `/store` are not on the GET allowlist, so they return 403 too (`/stores` and `/asset-units` also deny the role inside the router: `get_zone_ids_for_user` returns full access for `site_manager`, so scoping alone would not). Other roles retain the matrix above. Frontend routes are now guarded for site managers.

GET /api/settings/users/{user_id}/sites
  Auth: admin/director; target user must be in the caller's organization (404 otherwise).
  Returns: `[{site_id, site_name, assigned_date}]` for active assignments.

PATCH /api/settings/users/{user_id}/sites
  Auth: admin/director; target must have role `site_manager` (400 otherwise).
  Body: `{site_ids: [UUID]}`. Deduplicates IDs; validates all sites are in the caller's organization (404 on any missing/out-of-tenant site) before replacing assignments. Empty array revokes all assignments.
  Returns: the same array as GET. Replacement is atomic, serialized by a lock on the user row.
  Compatibility aliases: GET/PATCH `/api/users/{user_id}/sites`.

GET /api/events
  Query: `site_id?`, `page=1`, `page_size=25` (1–100).
  Returns: `{events: [{id, site_id, title, description, event_date, status, created_at}], total, page, total_pages}`.
  Tenant + zone/site scope applies before counting and pagination.

POST /api/events
  Auth: admin/director/hr/zone_manager/site_manager.
  Body: `{site_id: UUID, title: string (1–200), description: string (1–10000), event_date: YYYY-MM-DD}`.
  Returns: event, HTTP 201. Unassigned site: 403; nonexistent tenant site: 404.

GET /api/events/{event_id}
  Returns: event, or 404 if missing/out of scope.

Allocation writes retain their existing `/api/allocations/sites/{id}/allocate`, `/api/allocations/employees/{id}/transfer` and `/api/allocations/sites/{id}/allocations/{employee_id}` paths; all return 403 for site managers. GET `/api/allocations/sites/{id}/guards` is the read-only guards-tab exception.


Resource aliases: POST `/api/sites/{site_id}/allocate`, POST `/api/employees/{employee_id}/transfer`, DELETE `/api/sites/{site_id}/allocations/{allocation_id}`. The delete alias resolves the allocation ID within the tenant/site, then uses the existing deallocation rules. Site managers receive 403 on all three aliases.

### Guard leave (backend only, 2026-12-16)

All paths below start with `/api`. Roles: `admin`, `director`, `hr` and `zone_manager` may read;
zone managers are restricted to guards in their assigned zones on every request. Other roles are denied.
Requests and cover are for active/rehired employees of type `guard` only.

| Method/path | Behavior |
|---|---|
| GET /leave-types | All configured types, including inactive types |
| POST /leave-types | Admin/director/HR create a type |
| PUT /leave-types/{id} | Admin/director/HR replace type configuration; no hard deletion |
| GET /leave-requests | Filters: employee_id, status, overdue_return; page/page_size (max 100). Envelope: leave_requests, total, page, page_size, total_pages |
| POST /leave-requests | employee_id, leave_type_id, start_date, end_date, reason, document_url?; days calculated server-side |
| GET /leave-requests/{id} | Request, audit fields, on_leave, overdue_return and contract-end warnings |
| POST /leave-requests/{id}/approve | Admin/director/HR; body {decision_note?}; only pending; requester and linked employee cannot decide their own request |
| POST /leave-requests/{id}/reject | Same permission/state checks as approve; body {decision_note?} |
| POST /leave-requests/{id}/cancel | Admin/director/HR: pending or future approved; zone manager: own pending request only; body {decision_note?} |
| POST /leave-requests/{id}/return | Admin/director/HR; body {actual_return_date}; approved to completed |
| GET /leave-requests/{id}/relievers | Cover records, with their original date ranges |
| POST /leave-requests/{id}/relievers | Scoped request roles; body {reliever_employee_id, site_id, start_date, end_date} |
| DELETE /leave-requests/{id}/relievers/{id} | Remove pending or future cover; historical approved cover cannot be deleted |
| GET /allocations/available-guards | Same checks as allocate; with end_date, also excludes leave anywhere in the window (relief-cover search) |
| GET /allocations/sites/{id}/duty-roster | on_date defaults to Tanzania today; excludes leave and includes effective relief cover; site managers may read only assigned sites |

Type bodies: name, days_allowed?, cycle_months?, pay_rule (full/half/unpaid/tiered, default full),
full_pay_days?, requires_document (default false), active (default true). Entitlement/pay fields are
metadata only. Maternity and Compassionate start inactive with unconfigured days/cycles.

`document_url` accepts an existing employee document's GCS object path belonging to this guard and
organization, not a public/signed URL. Use the existing document upload and signed-URL endpoints.
Sick leave requires a document at submission and approval.

Employee list/detail/write responses add `on_leave`, `overdue_return`, and `display_status`.
`display_status` is on_leave during approved leave covering today, otherwise employment_status.
The stored employment_status is preserved; direct writes of on_leave are rejected. Existing legacy
on_leave values are not silently migrated. The frontend shows these fields on the employee list/page (guard leave UI part 2, 2026-12-17).

No balance endpoint, accrual, entitlement limit warning, or payroll adjustment is implemented.

### Bulk SMS (backend only, Part 1, 2026-12-16)

Base: `/api/sms` · Files: `backend/routers/sms.py`, `services/beem.py`, `utils/sms.py`, `utils/sms_dispatch.py`.
Roles: `admin`, `director`, `hr` any recipient; `zone_manager` only active employees whose region is in their zones and only
their own campaigns; every other role 403 (`site_manager` is also stopped by the middleware; permission key `sms` = no access).
Phones and rendered texts are resolved on the server; the client never sends them. See BUSINESS_RULES.md "Bulk SMS".

Recipient body (preview and create): `recipients: {employee_ids?: [uuid], employee_filter?: {employee_type?: guard|staff, zone_id?,
region_id?, site_id?, unallocated?: bool}, client_ids?: [uuid], manual_numbers?: [string]}` (each list ≤ 5000). `message`: 1–2000
chars, placeholders `{first_name}` `{guard_no}` `{site_name}` `{zone_name}`. Empty/blank message → 422.

| Method/path | Behavior |
|---|---|
| GET /sms/settings | Any SMS role. `{dry_run, configured, max_recipients, confirm_above: 50, max_segments: 5}` (no secrets) |
| POST /sms/preview | Body `{message, recipients}`. Writes nothing. Returns `{dry_run, valid_count, invalid_count, duplicate_count, no_phone_count, out_of_zone_count, not_found_count, is_unicode, max_segments, total_segments, over_segment_limit_count, placeholders_used, distinct_texts, requires_confirm, max_recipients, over_recipient_limit, samples: [{name, recipient_type, text}] (≤3), issues: [{reason: invalid|no_phone|duplicate|not_found, recipient_type, recipient_id, name, phone (as stored; normalised for duplicates), duplicate_of}] (≤5000), issues_truncated}`. Out-of-zone employees are counted only, never listed |
| POST /sms/campaigns | Body `{message, recipients, name?, scheduled_at?, confirm?}` → 201 campaign (below) + `preview` counts + `dry_run`. 400: no valid recipients, more than `SMS_MAX_RECIPIENTS`, any message over 5 parts, more than 50 recipients without `confirm=true`, `scheduled_at` not at least 1 minute ahead. 503 when live sending is not configured (nothing is written). Without `scheduled_at` the campaign is sent inside this request (≈20 s budget); what remains stays `sending`. A naive `scheduled_at` is read as Africa/Dar_es_Salaam. |
| GET /sms/campaigns | Params `status`, `search` (name/message), `date_from`, `date_to` (created_at), `page`, `page_size` (≤100, default 25). Envelope `{campaigns, total, page, page_size, total_pages}`, newest first |
| GET /sms/campaigns/{id} | Params `status` (message status), `page`, `page_size` (≤500, default 100). `{campaign, messages: [{id, recipient_type, recipient_id, name, phone, rendered_text, segments, status, provider_message_id, error, sent_at}], total, page, page_size, total_pages}`. 404 for other orgs and for a ZM's non-own campaign |
| POST /sms/campaigns/{id}/cancel | Only `queued`/`draft` with no message attempted yet → `cancelled` (messages stay `pending`, never sent). Otherwise 409 |
| POST /sms/campaigns/{id}/process | Continue sending (≈20 s budget). 409 if scheduled in the future; 503 if not configured |
| GET /sms/balance | Admin/director/hr. `{credit_balance, dry_run}` (`credit_balance` null in dry-run). 502 provider error, 503 not configured |
| POST /sms/dispatch | No JWT. Header `X-Dispatch-Token` must equal `SMS_DISPATCH_TOKEN` (401 otherwise; 503 if the variable is unset). Processes due campaigns of every org (scheduled_at ≤ now or send-now leftovers), oldest first, up to 50 per call within ≈20 s. Returns `{due, processed: [{id, status}]}` |

Campaign object: `{id, name, message, status, recipient_count, segments, scheduled_at, sent_at, created_at, created_by, cancelled_at,
provider_invalid_count, status_counts: {pending, sent, failed, delivered}}`.
