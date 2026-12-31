---
last_updated: 2026-12-31
generated_by: codebase analysis
status: auto-generated — keep in sync when making changes
---

# Business Logic Reference

This documents rules **as implemented in code** (with file references). Where a commonly assumed rule
is *not* enforced, it says so explicitly — do not assume a rule exists just because it is listed in
`memory/PRD.md` or in a ticket.

## Core Rules

1. **Tenant isolation** — every record carries `org_id`; every query must filter by the `org_id` claim in
   the JWT. There is no DB-level enforcement (no FK, no RLS). (`models/base.py`, all routers)
2. **Roles** — `admin`, `director`, `hr` are *full-access* roles; `zone_manager` is *zone-scoped*.
   Legacy roles `manager`, `supervisor`, `guard`, `viewer` exist in the enum; the UI cannot assign them.
   (`models/enums.py`, `frontend/src/constants/userRoles.js`)
3. **Zone managers are scoped to their assigned zones** — scope = active rows in `user_zone_assignments`
   for the user (`middleware/zone_scope.py`). Applied to: employee list, employees-for-issuance, client
   list (clients with ≥1 site in scope), site list, zone list, daily logs (all endpoints), allocate /
   deallocate / transfer, employee report, asset issuance to employees, ZM dashboard.
   **Not applied** to detail endpoints (`GET /employees/{id}`, `/sites/{id}`, `/clients/{id}`, `/zones/{id}`,
   `/regions/*`), allocation read endpoints, contracts, payroll, invoices, inventory, reports/contract-expiry.
   A zone manager with zero assigned zones sees nothing in scoped lists.
4. **Geography**: Zone → Region → (Sites, Employees). A site's / employee's zone is derived via
   `region_id → regions.zone_id`. A region belongs to one zone at a time; transferring a region moves all
   its sites and employees with it (historic `zone_id` snapshots on allocations/daily logs/payrolls are not
   rewritten). Records with `region_id = NULL` fall outside every zone (invisible to zone managers).
5. **User management is admin/director only** (`routers/users.py`), including zone assignments.
6. **Zone access comes from user zone assignments, not from `zone_managers`.** The `zone_managers`
   table links an *employee* whose `job_title` is exactly `"Zone Manager"` to a zone for display; it
   grants nothing.
7. **Human-readable IDs are auto-generated** as "highest existing code + 1", per org:
   `EMP0001` (employees), `G0001` (guard_no), `CON0001` (contracts), `CLT0001` (clients),
   `SITE001` (sites — 3 digits), `PAY0001` (payroll), `INV0001` (invoices). They are not DB-unique.
8. **One active contract per employee** — enforced by the contracts router (creating/renewing expires
   the previous active contract; extending refuses if another is active). Not enforced by a DB constraint
   and bypassable via the legacy `/employees/{id}/contracts` endpoints.
9. **Contract expiry is automatic** — at every backend startup (all orgs) and via
   `POST /api/contracts/run-expiry-check` (caller's org): active contracts with `end_date < today` become
   `expired` (`auto_expired = true`) and the employee becomes `inactive`. There is no scheduler/cron.
10. **Site deactivation requires approval** by `admin`, `director` or (legacy) `manager` — `hr` and
    `zone_manager` can only request. Approval ends all active guard allocations at the site.
    (Bypass: `PUT /sites/{id}` with `status: "inactive"` is not blocked, and the edit form offers it.)
11. **Contract extension has no approval step** — it is executed immediately by `admin`, `hr` or
    `zone_manager` (note: `director` is *not* allowed). "Extension needs MD approval" is **not implemented**.
12. **Guard-to-site region matching is not enforced** — any available employee can be allocated to any
    active site the caller may manage. "Guard can only be assigned to a site in their region" is **not
    implemented**.
13. **Files are stored as GCS object paths, never URLs**; signed URLs (60 min) are generated on read.
    `GET /files/signed-url` only signs paths that belong to an employee document/photo of the caller's org.
14. **Phone numbers** must be Tanzanian: `^(\+255|0)[67]\d{8}$` (employee create — backend; clients,
    sites, referees, NOK — frontend only). **NIN** must be exactly 20 digits (employee create).
15. **Money** is stored as `Float` and formatted as TZS; no currency column, no tax/VAT anywhere.

## Module-by-Module Rules

### HR / Employees
File: `backend/routers/employees.py`

- Create requires: first_name, last_name, nationality, phone_1 (TZ format), physical_address (≥5 chars),
  job_title. Optional NIN must be 20 digits; phone_2 TZ format. `region_id` must belong to the org.
- `employee_id` and `guard_no` are auto-assigned on create (every employee gets a guard number).
- `date_joined` in the request is stored as `hire_date`; legacy quirk: if only `termination_date` is sent,
  it is treated as the hire date.
- Updates (`PUT`) skip most validators; `employment_status` except `on_leave` can be changed directly via update (bypassing
  offboard/rehire logic). The frontend's `mapEmployeePayload` always sends `employment_status`.
- Delete is a hard delete with ORM cascades (bank, referees, NOK, contracts, documents, history, payrolls,
  periods, zone-manager rows). It fails if the employee has allocation/transfer history.
- **Profile completion** (`compute_completion`): 8 sections × 12.5 %:
  basic details (11 fields: first_name, last_name, gender, date_of_birth, nationality, nin, phone_1,
  physical_address, hire_date, employment_status, job_title — partial credit), photo (GCS `photo_path`
  only), bank details (≥1 account with bank_name + account_number + account_name), referee (≥1 with name,
  phone, relationship), next of kin (≥1 with name, phone_1, relationship), contract (has an active
  contract), assets (share of **required** kit items currently held; 100 % if the org has no kit or no
  required items), documents (≥1 document row). Filter buckets: complete = 100, nearly_complete = 75–99,
  incomplete < 75.
- **Kit score** (list column / filter): `issued distinct kit items / total kit items`; "complete" when all
  kit items (required and optional) are held. "Held" = an issuance with `quantity_returned <
  quantity_issued`.
- Only `active` or `rehired` employees can be issued assets or offboarded.
- **Former-employee scoping** (`ACTIVE_EMPLOYMENT_STATUSES` / `FORMER_EMPLOYMENT_STATUSES` in `models/enums.py`):
  - Current = `active`, `rehired`. Former = `resigned`, `terminated`, `absconded`, `inactive` (contract-expired
    departures are stored as `inactive`). `on_leave` is neither and is hidden from the default list.
  - Former employees never appear in the main list (`GET /employees` defaults to active+rehired and drops former
    statuses even when `status_filter`/`status_in` asks for them), never count in `counts.total_active`/guards/staff,
    and never appear in any selector (`/employees/for-issuance`, `/allocations/available-guards`, payroll, user-link and
    zone-manager pickers use `status_in=active,rehired`).
  - Only `admin`/`director`/`hr` may see them: `GET /employees/inactive` (403 otherwise), `include_inactive=true` on
    `GET /employees` (403 otherwise), and `counts.former_total` (null for other roles; never added to active totals).
  - `/employees/inactive` derives `departure_reason`/`last_working_date` from the latest employment period
    (fallback: `termination_date`, and the reason implied by status). Rehire from the Former section returns the
    employee to the active list (status `rehired`).
  - Frontend: Former Employees is a collapsible panel under the active list, rendered only for those roles; the sidebar
    Employees badge shows `counts.total_active`.
- **Offboarding** (`POST /employees/{id}/offboard`):
  - Departure reason → status: resigned→resigned, terminated→terminated, contract_expired→inactive,
    absconded→absconded, other→inactive. `termination_date = last_working_date`.
  - Asset handling: listed returns are processed; if reason is `absconded`, **every** outstanding
    issuance is written off as absconded; otherwise only the ones listed as absconded. Remaining
    outstanding assets do not block offboarding (count returned as `assets_outstanding`).
  - Current employment period closed (end_date, reason, notes, `ended`) — only if `current_period_id` is set.
  - `end_active_contract` (default true) → active contract becomes `terminated` with reason = notes or
    departure reason.
  - Active site allocation ended; employee becomes `available` with no current site.
- **Rehire** (`POST /employees/{id}/rehire`): allowed from resigned / terminated / absconded / inactive.
  Creates employment period #`total_employment_periods + 1`, status `rehired`, `hire_date = rehire_date`,
  clears `termination_date`. No contract is created (must be added separately).
- Employment periods are **not** created on employee creation (migration back-filled period 1 for
  employees that existed in May 2026).
- Documents: types national_id | referee_id | next_of_kin_id | contract | certificate |
  disciplinary_letter | other; PDF/JPEG/PNG/WEBP ≤ 20 MB. Photos: JPEG/PNG/WEBP ≤ 5 MB; uploading replaces
  (deletes) the previous GCS photo.
- One user account per employee (users router).

### Contracts
File: `backend/routers/contracts.py`

- Duration is **3 or 6 months only** for create and renew; `end_date = start_date + duration` (calendar
  months via `relativedelta`). Extensions allow 1–24 months.
- Create: always `active` immediately (no draft/approval). Any existing active contract is expired,
  marked `auto_expired`, `termination_reason = "Superseded by new contract CON…"`, `superseded_by` set; the
  response carries a `warning`. Employee status → `active`.
- Patch: only active contracts; only `salary_amount` and `notes` may change. Expired/terminated contracts
  are read-only.
- Terminate: only active contracts; type `terminated` or `mutual_termination`; reason ≥ 20 characters;
  date defaults to today; employee status → `terminated` (for both types).
- Renew: only from a **non-active** contract; creates a new active contract (old one untouched unless
  some other contract is still active, which is then expired); employee → `active`.
- Extend: roles admin/hr/zone_manager; only active contracts with an end date; refuses if another active
  contract exists; new contract starts on the old `end_date` (same day, not +1) and inherits job title /
  workstation; salary optionally updated (`new_salary > 0` required when `update_salary`); old contract →
  `expired` with `auto_expired = false`, `superseded_by = new`. `is_extension`/`extended_from_id` form a
  chain. Employee status is not changed.
- Auto-expiry: see Core Rule 9.
- Payroll prefills base salary from the active contract (`GET /employees/{id}/active-contract`).

### Sites & Allocation
Files: `backend/routers/sites.py`, `backend/routers/allocations.py`, `backend/routers/clients.py`

Clients:
- Create requires client_name, contact_person, phone_1, address (frontend also validates TZ phone and
  email formats). Status: active | inactive | prospect (no transitions enforced).
- Deleting a client cascades its sites (fails if invoices/payments/allocations exist).

Sites:
- A site must belong to a client of the same org; `region_id` optional (but without it the site has no
  zone: zone managers can't see it, can't log it, allocations get `zone_id = NULL`).
- Status values active | inactive | under_review.
- **Deactivation workflow**: request (any user; site must be `active`; reason ≥ 20 chars; no other
  pending request) → notifications to all active admin/director/manager users → approve (site `inactive`,
  all active allocations ended today, those guards → `available`, requester notified) or reject (request
  cleared, requester notified with reason). Reactivate (approver roles) only from `inactive`; guards are
  not restored.

Allocations:
- **Dates:** `end_date` is the last day at the site (inclusive). A new allocation may start **on** another's `end_date`
  (handover day). "Today" is Africa/Dar_es_Salaam (`local_today()`).
- **Conflicts** are decided by allocation rows (status not `cancelled`) through `leave_service.allocation_conflicts`, never by
  `availability_status`. A dated row conflicts only if its `end_date` is after the new start.
- A guard has at most one `active` row (partial unique index `uq_esa_one_active_per_employee`). If older data holds more,
  transfer returns 409 "Allocation data conflict"; removing the guard from one of the sites repairs it.
- Allocate: only active/rehired guards; not at an `inactive` site or one with `deactivation_status = pending_approval`.
  Leave (pending/approved) covering the start date blocks; leave starting later does not. Being booked as a reliever on or
  after the start date blocks. `GET /allocations/available-guards` applies exactly these checks (`allocation_blockers`).
- With an `end_date`, `available-guards` is a relief-cover search: leave anywhere in the window excludes the guard.
- Transfer: the destination must be an active, different site with no pending deactivation request; `transfer_date` ≥ the current start. The old row ends the day
  before `transfer_date`; if that is before its start (same-day correction) it becomes `cancelled`. A `guard_transfers` audit
  row is written (`completed`). The guard's own leave blocks it only when relief cover is booked at the old site on or after
  `transfer_date`; the guard's reservations as a reliever still block overlapping dates.
- Deallocate (admin/director/hr/zone_manager): optional `end_date` (last day; default today; ≥ start; may be in the future).
  404 if the guard has no active allocation at that site. Without `end_date`, a row that has not started is `cancelled`.
- **Scheduled changes:** a future-dated allocate/transfer/removal leaves `current_site_id` and `availability_status` alone until
  its date. Employee responses, site guards and the zone overview derive the current site from rows dated today. The stored
  columns (used by filters, counts, reports, SMS and site-manager scope) catch up in `apply_due_allocations`, which runs at server
  startup and on every allocate/transfer/deallocate of the org (KI-72).
- Zone managers must be assigned to the site's zone to allocate/deallocate, and to **both** zones for a
  transfer. Full-access roles are unrestricted.
- Allocation stores a `zone_id` snapshot of the site's zone.
- Deactivation approval and offboarding end open rows today and cancel rows that have not started.
- Not enforced: region matching, site headcount limits.

### Assets & Inventory
Files: `backend/routers/inventory.py`, `issuances.py`, `guard_kit.py`, `asset_types.py`, `store.py`,
`write_offs.py`, and the asset endpoints in `employees.py`

- **Stores**: one store per region plus at most one optional central store with no region (the seeded/legacy store is the
  central one). Created and edited via `/api/stores` by admin/director/hr; zone managers read stores of their zones only.
  Count-based items belong to a single store (default: the oldest); the legacy `/store` endpoints work on the oldest store.
- Stock arithmetic per item: `current_count` = owned units (incl. issued), `issued_count` = units out,
  `available = current_count − issued_count`, `written_off_count` cumulative,
  `total_value = unit_cost × current_count`.
- Every movement writes an `inventory_transactions` row: receive (in), issue (out), return (in),
  write_off (out), adjustment (in/out).
- Receive: quantity > 0; optionally updates `unit_cost` (last cost wins — no averaging).
- Issue: quantity > 0 and ≤ available; employees must be `active`/`rehired`; recipient name snapshotted.
  Zone managers may only issue to **employees** in their zones (`POST /issuances` and
  `POST /employees/{id}/assets/issue`). The UI issues to employees only from the employee's Assets tab
  and to sites only from InventoryDetail.
- Return: quantity 1..outstanding; `issued_count` decremented; status → partially_returned /
  fully_returned. Cannot return a `fully_returned` or `lost` issuance.
- Write-off (from stock): quantity ≤ available; decrements `current_count`, increments `written_off_count`;
  reasons damaged | lost | expired | obsolete | other; optional `approved_by` (not enforced). Linking an
  active issuance marks it `lost`.
- Absconded (bulk-return or offboard): outstanding units are written off (`reason = absconded`),
  decrementing both `issued_count` and `current_count`; issuance → `status = lost`,
  `return_status = absconded`, `absconded = true`.
- Adjust: `out` limited to available.
- Delete item only when `current_count == 0` and `issued_count == 0`. Delete asset type only when no
  items use it.
- Overdue: an issuance with `expected_return_date < today` and still outstanding (`status == active` in
  issuances API; `return_status in (pending, partially_returned)` in employee asset APIs).
- **Guard kit**: org-wide list of inventory items every guard should hold, each `is_required` or optional;
  an item can appear once. Manage: admin/director/hr; delete: admin/director.

#### Individual asset tracking (Phase 1 registration, Phase 2 issue/return)
Files: `routers/asset_units.py`, `routers/stores.py`, `utils/asset_units.py` (pure rules), `utils/asset_unit_ops.py` (DB operations shared with the
employee bulk-return and offboard); `utils/asset_unit_reports.py` (Phase 3 read-only reporting: reconciliation sections, issuance/dashboard totals).
Unit codes are typed by hand. Scanning is cancelled; Phase 4 is not planned. Phase 3 includes text label printing, calibration, unit history and code search (backend and Stage B UI implemented locally).
- **Tracking mode**: an item is `bulk` (default; all rules above unchanged) or `individual`. An item may become `individual` only with
  `current_count = 0`, `issued_count = 0`, no issuance history and a `short_code` (409); it cannot go back to `bulk` once it has units.
  For individual items receive / issue / return / write-off / adjust return **409**; the stored count fields stay 0 (the numbers shown are derived, see Totals).
- **Codes**: `SHORT-REGION-0001`: item `short_code` (2–4 letters, unique per org) + series region code (2–4 letters, unique per org,
  from `regions.region_code`) + serial, 4 digits growing to 5 after 9999. Both codes are immutable once any unit uses them and a used
  series code is never reassigned.
- **Series region** = the receiving store's region; a regionless (central) store requires the series region chosen at registration
  (it must be an existing region code). A store whose region has no code cannot receive units until the code is set.
- **Registration**: `POST /asset-units/register` creates N units in one transaction and returns their codes. Serials come from one atomic
  counter upsert per (item, series), so parallel registrations never collide and there are no gaps; never max+1.
- **One live unit per code per org** (DB partial unique index): a code is free again only when its unit is `written_off`.
- **Statuses**: in_store, issued, damaged, lost, absconded, written_off. Transitions: `in_store → issued` (issue) · `issued → in_store | damaged | lost`
  (return) · `issued → absconded` (abscond) · `lost | absconded → in_store | damaged` (recovery) · `in_store | damaged | lost | absconded → written_off`.
  An `issued` unit can never be written off directly: return it, or mark it lost/absconded, first. Every change writes an event.
- **Issue** (`POST /asset-units/issue`): by unit code (typed, pasted or a range expanded by the client), to an active/rehired employee or a site, **all or
  nothing** in one transaction. Only `in_store` units are issuable, otherwise 409 naming every offending code. Rows are locked `FOR UPDATE ORDER BY id`, so
  of two concurrent issues of one unit exactly one wins. The `issue_date` is the client's local date: required, never defaulted, rejected when in the future.
  The issuing store is the unit's own store; the guard's region store is only the UI's default for picking units. **Cross-region issuing is allowed and
  never blocked**; `cross_region` is recorded on the `issued` event when both the unit's store region and the holder's region are known and differ.
- **Return** (`POST /asset-units/return`): good|fair → `in_store`, poor|damaged → `damaged` (unit condition `poor`, the event keeps `damaged`), lost → `lost`.
  The receiving store defaults to the guard's region store (else the unit's store) and can be changed; a lost unit keeps its store. `return_date` ≥ the unit's
  issue date and not in the future. Holder cleared (event keeps it). **Recovery**: lost and absconded units can be returned by admin/director/hr (event
  `recovered`, same mapping, `lost` rejected).
- **Absconded**: marks the units `absconded` and **keeps the holder** (and issue date) for the record; admin/director/hr only. Bulk-return `unit_absconded` and
  the offboard use the same operation. They do not write `written_off_register` rows or touch counts (those are the bulk side).
- **Offboard with units**: units are returned and/or absconded in the same transaction as the rest of the offboard. An `absconded` departure marks every
  unit the guard still holds absconded. Any offboard that touches units (including that automatic abscond) is admin/director/hr only and is refused
  before any write. Units not mentioned on other departures stay `issued` and are reported as `units_outstanding`.
- **Roles**: issue/return = admin, director, hr and zone_manager (ZM: guard in their zones, unit/receiving store in their zones, employees only — site-held
  units are admin/director/hr); abscond, recover and offboard-with-units = admin, director, hr; site_manager has no access. Units are not mirrored into
  `inventory_issuances` (the unit event log is their history), so the issuances summary, the dashboard counter, store totals and the asset reconciliation
  report **read `asset_units` directly** (Phase 3, below).
- **Where issued units are counted (Phase 3)**: *outstanding units* = status `issued`. The issuances summary adds them to `total_outstanding` /
  `total_value_outstanding` (also shown alone as `unit_outstanding`), the admin dashboard adds them to `outstanding_assets`, and store totals add
  `in_store + issued + damaged` units by the unit's own store (lost and absconded are separate counters, never added). Scoping: issued and absconded
  units belong to the **holder's** region/zone; a lost unit has no holder, so it belongs to its **store's** zone; the central store is in no zone.
  Zone managers only get the units that fall in their zones. Value = unit cost, else the item's cost, else 0.
- **Asset reconciliation report with units**: per employee the unit codes (and size) held; only `issued` units of active/rehired employees count as held.
  Units issued to employees who have since left are listed in their own section ("Issued to former employees", by the holder's zone), and lost/absconded
  units in a third ("Lost and absconded units": absconded by the holder's zone, lost by the store's zone). A zone manager sees every unit held by their
  own guards even if the unit's store is in another zone.
- **Guard kit / profile completion**: an individually tracked kit item counts as held when the guard holds **at least one `issued` unit** of it. Lost and
  absconded units do not count. Same rule in the overview, the completion score, the employee list kit score and the `kit_status` filter.
- **Replacement**: `POST /asset-units/{id}/replace` registers a new physical unit that reuses a written-off unit's exact code
  (`generation + 1`, `replaces_unit_id` set). Refused unless the old unit is `written_off`, the newest generation, and not already replaced.
  History (events, replacement chain) is keyed on the unit id, never the code.
- **Derived counts** (item list/detail): for individual items `current_count = in_store + issued + damaged`, `issued_count = issued`, `available_count = in_store`,
  `written_off_count = written_off`; `lost` and `absconded` are shown as their own counts and are in none of those; `total_value` covers the same statuses as
  `current_count`; `registered_count` (every unit row) always equals the sum of `unit_counts`. Store totals (`GET /store`, `/stores`), the dashboard counter,
  the issuances summary and the reconciliation report include units since Phase 3 (KI-49 closed); `GET /asset-units/summary` gives per-store, per-status counts.
- **Access**: registration, replacement, write-off and store management = admin/director/hr; zone_manager reads stores/units whose store region is in their
  zones (the central store is outside every zone) and issues/returns as above; site_manager has no access.

### Payroll
File: `backend/routers/payrolls.py`

- One payroll record per employee per month (`YYYY-MM`) — API check + DB unique constraint.
- `net_pay = base_salary + allowances + overtime − deductions`, recomputed on every update.
- Base salary is prefilled in the UI from the active contract's `salary_amount` (editable).
- Status flow in the UI: draft → approved → paid (PayrollDetail buttons). The backend accepts any status
  value on create/update and any transition; `pending` and `cancelled` exist but are unused by the UI.
- Only `draft` payrolls can be deleted. Paid payrolls remain editable via the API.
- Bulk create skips unknown employees and existing (employee, month) pairs, reporting them in `errors`.
- `zone_id` is optional and informational (list filter); bulk entries don't set it.

### Invoices & Payments
File: `backend/routers/invoices.py`

- Invoice = client + one or more sites, each with line items (`guard` or `asset`, quantity × rate).
- `amount = round(quantity × rate, 2)`; site subtotal = Σ amounts; `grand_total` = Σ subtotals — always
  computed server-side. No tax/VAT/discounts.
- Sites on an invoice must be in the org; the UI only offers the selected client's active sites, the API
  does not check the client match. `site_name` is snapshotted.
- Dates are `YYYY-MM-DD` strings; month filter is a string prefix match on `issue_date`.
- Status flow in the UI: draft → sent → paid | overdue; overdue → paid. The API accepts any status and
  any transition; `cancelled` is never offered. Nothing marks invoices overdue automatically.
- Editing is allowed in every status via the API; updating `sites` replaces all sites/items.
- Only `draft` invoices can be deleted.
- Payments: always recorded as `completed`; may be allocated to invoices of the org; allocations are not
  validated against the payment amount or invoice balance and do not change invoice status. There is no
  payments UI.
- Printing: InvoiceDetail renders an HTML invoice (with org address and bank details from
  `GET /organization`) into a popup and triggers `print()`.

### Daily Logs
File: `backend/routers/daily_logs.py`

- **One log per site per day** (`uq_daily_logs_org_site_date`); submissions upsert.
- Each log has two shifts, morning and evening, submitted separately. `log_status`:
  both submitted → `complete`; only morning → `morning_only`; only evening → `evening_only`; neither →
  `incomplete`. "Pending" filter = anything not complete.
- Only for sites in the caller's org that are not `inactive`; zone managers only for sites in their
  zones (sites without a region are refused for them).
- Attendance per guard (unique per log): `shift_assignment` morning | evening | both; statuses present |
  absent | late | left_early | na. The shift a guard is not assigned to is forced to `na`.
- Default roster = guards with an active allocation at the site (UI loads them; API falls back to them
  if the attendance list is empty). Attendance employees must belong to the org.
- Shift assignments become fixed once either shift has been submitted.
- Submitting a shift also pre-fills the other shift's statuses if that shift has not been submitted yet.
- Incidents: types guard_absent | theft | complaint | injury | misconduct | other (UI list), severity
  low | medium | high; duplicates (same type + description) are ignored on re-submit.
- `overall_status`: normal | incident | critical (set by submitter, not derived from incidents).
- `zone_id` on the log is a snapshot of the site's zone at first submission; `submitted_by` = last
  submitter; `submission_time` = first creation.
- Present count = morning presents + evening presents (a "both" guard present all day counts twice).
- ZM dashboard: "unsubmitted today" = active sites in scope without a `complete` log for today.
- The UI disables re-saving a shift that is already submitted; the API does not prevent it.

### Events
Events now support paginated list, detail and create (`routers/events.py`, `EventsPage.js`). Each event belongs to an organization and site and records title, description, event date, creator and status `open`. Admin/director/HR can create and view organization events; zone managers are zone-scoped and site managers are site-scoped. The zone-manager dashboard counters remain placeholders; event editing/closure is not implemented.

### Notifications
Files: `backend/routers/notifications.py`, `backend/routers/sites.py`

- Notifications are per user; users only ever see and update their own.
- Only the site-deactivation workflow creates notifications:
  - `site_deactivation_request` → every active admin/director/manager in the org, `requires_action = true`.
  - `site_deactivation_approved` / `site_deactivation_rejected` → the requester.
  - `action_url` is a frontend route (`/sites/<id>`); clicking navigates there and marks it read.
- `requires_action` is never cleared automatically when the request is resolved.
- The list endpoint returns at most 20 newest; the header bell polls every 30 s and computes the unread
  badge from those 20.
- No email/SMS/push delivery.

### Reports
File: `backend/routers/reports.py`

- Contract expiry counts: active contracts ending today..+7 days and today..+30 days (org-wide).
  The dashboard shows the 7-day alert to full-access roles; the employee list shows a dismissable 30-day
  banner.
- Employee report filters: zones (intersected with a ZM's zones), regions, current sites, clients of
  current sites, employment/availability/contract statuses (`no_contract` = never had any contract),
  contract expiring within N days, has disciplinary letter (document type), has assets issued (issuance
  status active/partially_returned). Field groups are opt-in; bank/NOK/referee columns use the first
  related row. Preview = 10 rows. CSV export and print are client-side.

### Users & Auth
Files: `backend/routers/auth.py`, `backend/routers/users.py`, `backend/utils/auth.py`

- Inactive users cannot log in (403). Deactivation does not revoke already-issued tokens.
- Emails are lower-cased on create/update via the users API; login compares exactly.
- Access token 30 min, refresh token 7 days; the frontend does not refresh (session ends at 30 min).
- Logout revokes all of the user's refresh tokens.
- Forgot password is a no-op placeholder.
- The seed creates `admin@securityops.com` / `Admin123!` for the demo org if the org doesn't exist.

## Status Flows

### Employee (`employees.employment_status`)
```
             create (default)            offboard(resigned)      → resigned ─┐
   ───────────────► active ─────────────offboard(terminated)     → terminated┤
                      │  ▲              offboard(absconded)      → absconded ├──rehire──► rehired
                      │  │              offboard(contract_expired|other) → inactive ┘        │
                      │  │                                                                  │
                      │  └── contract create/renew (any status → active)                    │
                      ├── contract terminate / mutual_termination → terminated               │
                      └── contract auto-expiry → inactive                                    │
   rehired ── offboard (same mapping as active) ─────────────────────────────────────────────┘
   on_leave: derived from approved leave; direct employment_status=on_leave writes are rejected.
   Other employment statuses can still be set directly via PUT /employees/{id}.
```
Offboard is allowed only from `active`/`rehired`; rehire only from resigned/terminated/absconded/inactive.

### Availability (`employees.availability_status`)
`available ⇄ allocated` — allocate → allocated; deallocate / site deactivation approval / offboard →
available; transfer keeps `allocated`.

### Contract (`employee_contracts.status`)
```
 create/renew/extend ──► active ──terminate──► terminated | mutual_termination
                           │
                           ├─ end_date passed (startup or run-expiry-check) ─► expired (auto_expired=true)
                           ├─ superseded by create/renew ────────────────────► expired (auto_expired=true, superseded_by)
                           ├─ extended ──────────────────────────────────────► expired (auto_expired=false, superseded_by)
                           └─ employee offboarded (end_active_contract) ─────► terminated
 renew is allowed from any non-active status (creates a new contract).
 draft: only via legacy /employees/{id}/contracts; no workflow. No pending_approval status exists.
```

### Site (`sites.status` + `sites.deactivation_status`)
```
 active ──request-deactivation──► active + deactivation_status=pending_approval
            │                         ├─ approve ─► inactive + deactivation_status=approved (allocations ended)
            │                         └─ reject  ─► active + deactivation_status=NULL
 inactive ──reactivate──► active (deactivation fields cleared)
 PUT /sites/{id} can set active | inactive | under_review directly (no workflow).
```

### Client (`clients.status`)
active | inactive | prospect — set freely on create/update; no transitions enforced.

### Site allocation (`employee_site_allocations.status`)
`active → ended` (deallocate, transfer, site deactivation approval, offboard) or `active → cancelled` (it would have ended
before it started; `end_date` = the day before `start_date`; ignored everywhere). Never reopened.

### Guard transfer
Always `completed` on creation.

### Asset issuance (`inventory_issuances.status` / `return_status`)
```
 status:        active ──partial return──► partially_returned ──return rest──► fully_returned
                  │                              │
                  ├── absconded (bulk-return/offboard) / write-off link ──► lost
 return_status: pending ──► partially_returned ──► fully_returned      (only via employee bulk-return / offboard)
                  └──► absconded                                        (bulk-return / offboard)
 The generic POST /issuances/{id}/return updates `status` only; return_status stays 'pending'.
 Write-off with reference_issuance_id sets status=lost (only if status was 'active').
```

### Asset unit (`asset_units.status`, individually tracked items)
```
 in_store ──issue──► issued ──return good/fair──► in_store
    ▲  │                │  ├──return poor/damaged──► damaged
    │  │                │  ├──return lost──────────► lost
    │  │                │  └──abscond (hr+)────────► absconded   (holder kept)
    │  └─ write-off     └─ NOT directly writable (return / lost / absconded first)
    └── recovery (hr+): lost | absconded ──return good/fair──► in_store ; ──poor/damaged──► damaged
 in_store | damaged | lost | absconded ──write-off (hr+, reason ≥ 10 chars)──► written_off (terminal; the code can be reused by a replacement)
```

### Payroll (`payrolls.status`)
UI: `draft ──Approve──► approved ──Mark as Paid──► paid`; delete only in `draft`.
Enum also has `pending`, `cancelled` (unused). Backend accepts any transition.

### Invoice (`invoices.status`)
UI: `draft ──Send──► sent ──► paid | overdue`, `overdue ──► paid`; delete only in `draft`.
Enum also has `cancelled` (unused). Backend accepts any transition; nothing auto-sets overdue.

### Payment (`payments.status`)
Always created `completed`; `pending | failed | refunded` unused.

### Daily log (`daily_logs.log_status`)
`incomplete → morning_only | evening_only → complete` (derived from the two submitted flags).

### Employment period (`employment_periods.status`)
`active → ended` (offboard). New period created `active` on rehire.

### User zone assignment (`user_zone_assignments.status`)
`active → inactive` when zones are replaced via `POST /users/{id}/zones`.

### Site deactivation notification
Created unread with `requires_action`; `is_read` flips on click / mark-all; `requires_action` never cleared.

### Site managers (2026-11-03)

- `site_manager` is a system role. Access comes only from active `user_site_assignments`, never employee job title or zone assignment. No assigned sites means no data.
- `middleware/site_scope.py` follows the zone helper convention: `None` means no site restriction; an empty list denies all sites. Site managers bypass the zone filter and receive the site filter instead. Admin/director/HR and zone-manager behavior is retained.
- Employees, counts and selectors require `current_site_id` in assigned sites AND status `active`/`rehired`, even when a caller requests other statuses. Former employees, `include_inactive`, and out-of-scope employee details/subresources are denied. Historical log attendance also omits former or moved staff.
- Sites are restricted by ID; clients by existence of an assigned site. Client site lists include only assigned sites. Detail requests cannot bypass scope.
- Daily-log lists/details/check/submission and events are site-scoped. Submitting for an unassigned site returns 403; submitted attendance must reference current staff of that same site.
- Employees, sites, clients and employee assets are read-only. All employee/contract/allocation and site-deactivation writes return 403. The guards tab is available as a read-only exception to allocation access; only current assigned staff appear.
- Payroll, invoices, payments, reports, settings/user management, zones/regions, general inventory and allocation management are denied by the API dependency in `middleware/permissions.py`. Existing roles retain their previous inline checks.
- Admin/director alone assign sites. Replacement validates every site and target user against the tenant, locks the target user to serialize concurrent replacements, deactivates old rows, and inserts deduplicated active rows in one transaction. Empty `site_ids` revokes all site access. Target must be a site manager.
- Sidebar contains My Sites, My Site Staff, Daily Logs and Events. Direct disallowed frontend routes redirect to My Sites. `PermissionGate` hides mutations; cached data is cleared on login/logout to prevent sharing a previous user's results.
- Site assignments are checked on each API request. Existing JWT role-change expiry behavior remains as documented under authentication.

### Guard leave workflow (2026-12-16)

This backend-only workflow supersedes manual use of employment_status=on_leave.

- Dates count consecutive calendar days inclusively. Today uses Africa/Dar_es_Salaam.
- Pending/approved requests cannot overlap for a guard. Those requests also reserve the guard against
  overlapping relief cover, and against a new allocation starting during the leave. Later leave does not block an
  allocation; a transfer is blocked only by relief cover booked at the old site (see Allocations, 2026-12-31).
  Existing permanent allocation remains intact.
- Request/list/detail/cover permissions are org- and zone-scoped. Admin/director/HR decide requests;
  neither the requesting user nor a user linked to the leave guard may approve/reject it.
- Approval preserves employment status, contracts, employment periods, allocations and assets.
  Employee responses derive on_leave, overdue_return and display_status. The employee remains in active counts.
- Approved leave past end_date with no recorded return is overdue_return, not automatically completed.
- actual_return_date is the first day back (excluded from days used). Returning on start_date uses zero days.
  Return must be between start_date and today; late return does not extend approved days. Extension is a new request.
- Approved leave that has started must be completed by recording return, not cancelled. Zone managers may
  cancel only their own pending requests. HR/admin/director may cancel pending or future approved requests.
- Relievers must be active guards, free over the entire cover interval, and in the active site's region.
  Cover must be within leave dates, at the leave guard's allocated site. Pending cover reserves the reliever;
  only approved/completed leave contributes to historical duty rosters. Approval revalidates cover.
- Cover expires by its end_date or first return date, without a job or changes to permanent allocation.
  Daily-log default rosters and validation use the log date; guards on leave cannot be marked attending.
  Already stored attendance is not rewritten. Site-manager reads still exclude former employees.
- Offboarding cancels pending/approved requests starting after last_working_date in the same transaction.
  Offboarding a reliever removes future cover and truncates cover spanning departure. Existing past/current
  leave requests remain historical records; no automatic extension or absence penalty is inferred.
- Contract-end overrun is a warning, not a block. Sick documents must be existing same-guard, same-org documents.
- Tenant schedule writes take an organization row lock to serialize request/reliever changes, allocation,
  transfer, daily-log submission and offboarding. There is no database exclusion constraint; direct SQL bypasses it.

#### Deferred: entitlement and payroll (documented only)

Configuration seeds retain the requested policy: Annual 28 days/12 months/full pay; Sick 126 days/36 months,
first 63 full pay then half, document required; Paternity 3 days/12 months/full; Emergency 30 days/12 months/unpaid.
Maternity and Compassionate remain inactive with days/cycles to be configured by HR. These numbers do not
limit requests or calculate balances in this release.

Future entitlement work must define cycle anchors, rehire treatment, carryover and accrual before adding
balances, approved reservations and over-balance warnings. Return-adjusted days are recorded now, but no
entitlement engine or balance endpoint exists.

Future payroll work should apply full/half/unpaid/tiered rules per leave day, prorated by calendar days in
each payroll month; cumulative sick thresholds, policy snapshots, rounding and the salary components to
prorate need explicit treatment. Finalized payroll must never be rewritten by leave changes. Payroll code
and its existing behavior are unchanged in this release; existing finalized-edit weaknesses remain deferred.

### Bulk SMS (Part 1, backend, 2026-12-16)

Provider: Beem Africa (`services/beem.py`). Configuration only from environment variables (DEPLOYMENT.md); keys are never
stored or logged, and SMS logs contain no phone numbers. **Dry-run is on unless `SMS_DRY_RUN=false`**: rows are recorded as sent with a
`dryrun-…` id and nothing reaches Beem.

- **Who:** `admin`, `director`, `hr` ("general manager" maps here) may message any employee, client or manual number.
  `zone_manager` may message only active employees whose region belongs to one of their zones; out-of-zone employees are
  dropped and counted (`out_of_zone_count`, never named in the preview's `issues` list); client ids or manual numbers → 403; they see only campaigns they created.
  `site_manager` and every other role → 403. Provider balance: admin/director/hr only.
- **Recipients:** employees by id or filter (employee_type, zone, region, current site, unallocated = availability `available`),
  always only `active`/`rehired`; clients only `active`; manual numbers. Unknown/inactive/other-org ids count as `not_found`.
  Employee phone = `phone_1`, else `phone_2` (first that normalises); client likewise. Phones are never accepted from the client.
- **Phone numbers:** normalised to `255` + 9 digits starting 6 or 7. Accepted input: `0712…`, `+255712…`, `255712…`, `712…`
  (spaces, dashes, dots, brackets ignored). Anything else is `invalid`; no number at all is `no_phone`.
- **Duplicates:** one message per phone; the first source wins in the order employees → clients → manual.
- **Placeholders:** `{first_name}` `{guard_no}` `{site_name}` (current site) `{zone_name}` (region's zone), blank when unknown.
  Clients: `{first_name}` = first word of contact person, else the client name; other placeholders blank. Manual: all blank.
  Other `{…}` text is sent as typed. Identical rendered texts are sent in one provider request (≤1000 numbers each).
- **Segments:** GSM-7 160 chars in one part, 153 per part when longer (`^{}\[~]|€` count as 2); any non-GSM character makes
  the whole message Unicode: 70 / 67 (emoji count as 2). Flagged as `is_unicode` in the preview.
- **Limits (create):** message required (blank → 422), ≤2000 chars, every rendered message ≤5 parts; at least one valid
  recipient; ≤ `SMS_MAX_RECIPIENTS` (default 1000) valid recipients; more than 50 needs `confirm=true`.
- **Statuses.** Campaign: `queued` → `sending` → `sent` (all sent) | `partial` (some failed) | `failed` (none sent); `queued` →
  `cancelled` only before any message was attempted. Message: `pending` → `sent` | `failed` (`delivered` reserved for Part 3).
- **Sending (no work after a response):** messages are claimed in chunks of 1000 by committing `attempted_at` (row lock,
  SKIP LOCKED) before the provider call, then marked from the batch outcome. A claimed message is never sent again; one still
  `pending` 10 minutes after its claim becomes `failed` ("outcome unknown"). Send-now campaigns are processed inside the
  create request (≈20 s budget); leftovers and due scheduled campaigns continue via `POST /sms/campaigns/{id}/process` or the
  Cloud Scheduler call to `POST /sms/dispatch`. Scheduled times are stored in UTC; a time without offset means Tanzania time.
- **Provider retries:** only connection failures before the request was sent and HTTP 502/503/504 (2 retries with backoff).
  Never 4xx, never a read timeout (Beem may have accepted it), never a 200 with an error code.
- Out of scope in Part 1: frontend (Part 2), delivery reports/webhook and templates (Part 3).
