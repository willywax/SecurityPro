---
last_updated: 2026-12-31
generated_by: codebase analysis
status: auto-generated — keep in sync when making changes
---

# Database Schema Reference

## Connection

- **Engine**: `backend/db/session.py` — `create_async_engine(DATABASE_URL, pool_pre_ping=True,
  pool_size=5, max_overflow=10, pool_recycle=300, echo=False, future=True)`.
- **Driver**: asyncpg (`postgresql+asyncpg://...`). If the URL contains `sslmode=require`, `sslmode`
  and `channel_binding` query params are stripped and `connect_args={"ssl": "require"}` is passed
  (asyncpg does not understand libpq's `sslmode`). Alembic's `env.py` does the same for
  `sslmode in (require, verify-full, verify-ca)`.
- **Sessions**: `AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False,
  autocommit=False, autoflush=False)`.
  - `autoflush=False` matters: a `SELECT` issued after `db.add(obj)` will **not** see `obj` unless you
    call `await db.flush()` first (this is why bulk payroll ID generation is broken — see KNOWN_ISSUES).
- **Request dependency**: `db.dependencies.get_db()` yields a session, commits after the handler
  returns, rolls back on exception, closes in `finally`. Most handlers also call `await db.commit()`
  themselves.
- **Neon notes**: production DB is Neon (serverless Postgres, auto-suspends when idle).
  Mitigations present: `pool_pre_ping=True` (detects dead connections after suspend) and
  `pool_recycle=300`. Not present: Cloud Run `--min-instances`, any keep-warm ping, or connection
  pooler-specific settings (e.g. disabling asyncpg prepared-statement cache for PgBouncer). Every
  cold start also runs `seed_database()` and a global contract-expiry scan (`server.py` lifespan).
- **Alembic**: `backend/alembic/env.py` imports `db.base.Base` (which imports the models) for
  `target_metadata`, runs migrations async with `NullPool`, `compare_type=True`,
  `compare_server_default=True`. Run from `backend/`: `alembic upgrade head`.

### Conventions baked into every table

All models inherit `models.base.BaseModel` (abstract, `declarative_base()`):

| Column | Type | Nullable | Notes |
|---|---|---|---|
| `id` | UUID | NO | PK, default `uuid.uuid4()` (Python-side) |
| `org_id` | UUID | NO | Indexed (`ix_<table>_org_id`). **No FK** to `organizations`. Tenant key. |
| `created_at` | timestamptz | NO | `server_default=now()` |
| `updated_at` | timestamptz | YES | `server_default=now()`, `onupdate=now()` (ORM-side) |
| `created_by` | UUID | YES | User id of creator. **No FK.** Not set by every endpoint. |

These five columns are omitted from the per-table listings below unless something is special.

### Enum storage gotcha

`SQLAlchemy Enum(PyEnum)` persists the **member NAME** (e.g. `ACTIVE`), not the value (`active`),
unless `values_callable` is given. The initial migration therefore created native PG enum types with
UPPERCASE labels. Later migrations added lowercase labels (`resigned`, `absconded`, …) and then had
to add UPPERCASE twins (`f2a3b4c5d6e7`, `g3b4c5d6e7f8`). Current state:

| PG type / column | Stored as | Why |
|---|---|---|
| `user_role`, `employment_status`, `gender`, `marital_status`, `id_type`, `id_type_nok`, `contract_type`, `contract_status`, `client_status`, `site_status`, `payroll_status`, `invoice_status`, `item_type`, `payment_status`, `departure_reason` | UPPERCASE names | native enum, no `values_callable` |
| `availability_status` | lowercase values | model uses `values_callable` (type also has UPPERCASE labels added by `g3b4…`) |
| `employee_type` | lowercase values | model uses `values_callable` |
| `relationship` (referees/next-of-kin) | lowercase values in VARCHAR | `native_enum=False`, `values_callable` |
| `zone_status`, `region_status` | UPPERCASE names in VARCHAR | `native_enum=False`, no `values_callable` |

API responses always serialize the Python enum **value** (lowercase), so this only matters for raw SQL
and migrations. When writing raw SQL, compare with `UPPER(col::text)` or use the NAME form.

Many "status" fields are plain `String` columns, not enums (sites.deactivation_status,
inventory_*.status, employee_site_allocations.status, daily_logs.log_status, etc.). Their allowed values
are documented below and enforced (if at all) only in router code.

## Models Index

| Model class | Table | File |
|---|---|---|
| Organization | `organizations` | `backend/models/organization.py` |
| User | `users` | `backend/models/auth.py` |
| Role | `roles` | `backend/models/auth.py` (unused, "future use") |
| RefreshToken | `refresh_tokens` | `backend/models/auth.py` |
| Employee | `employees` | `backend/models/employee.py` |
| EmployeeBankAccount | `employee_bank_accounts` | `backend/models/employee.py` |
| EmployeeReferee | `employee_referees` | `backend/models/employee.py` |
| EmployeeNextOfKin | `employee_next_of_kin` | `backend/models/employee.py` |
| EmployeeContract | `employee_contracts` | `backend/models/employee.py` |
| EmployeeDocument | `employee_documents` | `backend/models/employee.py` |
| EmploymentHistory | `employment_history` | `backend/models/employee.py` |
| EmploymentPeriod | `employment_periods` | `backend/models/employee.py` |
| Client | `clients` | `backend/models/client.py` |
| Site | `sites` | `backend/models/site.py` |
| Zone | `zones` | `backend/models/zone.py` |
| ZoneManager | `zone_managers` | `backend/models/zone.py` |
| Region | `regions` | `backend/models/zone.py` |
| RegionTransfer | `region_transfers` | `backend/models/zone.py` |
| UserZoneAssignment | `user_zone_assignments` | `backend/models/user_zone_assignment.py` |
| EmployeeSiteAllocation | `employee_site_allocations` | `backend/models/allocation.py` |
| GuardTransfer | `guard_transfers` | `backend/models/allocation.py` |
| Payroll | `payrolls` | `backend/models/payroll.py` |
| Invoice | `invoices` | `backend/models/invoice.py` |
| InvoiceSite | `invoice_sites` | `backend/models/invoice.py` |
| InvoiceItem | `invoice_items` | `backend/models/invoice.py` |
| Payment | `payments` | `backend/models/invoice.py` |
| PaymentAllocation | `payment_allocations` | `backend/models/invoice.py` |
| AssetType | `asset_types` | `backend/models/inventory.py` |
| Store | `stores` | `backend/models/inventory.py` |
| InventoryItem | `inventory_items` | `backend/models/inventory.py` |
| InventoryTransaction | `inventory_transactions` | `backend/models/inventory.py` |
| InventoryIssuance | `inventory_issuances` | `backend/models/inventory.py` |
| GuardKitItem | `guard_kit_items` | `backend/models/inventory.py` |
| WrittenOffRegister | `written_off_register` | `backend/models/inventory.py` |
| Notification | `notifications` | `backend/models/notification.py` |
| DailyLog | `daily_logs` | `backend/models/daily_log.py` |
| DailyLogAttendance | `daily_log_attendance` | `backend/models/daily_log.py` |
| DailyLogIncident | `daily_log_incidents` | `backend/models/daily_log.py` |
| *Asset (legacy, table dropped)* | *`assets`* | `backend/models/asset.py` — dead |
| *AssetIssuance (legacy, table dropped)* | *`asset_issuances`* | `backend/models/asset.py` — dead |

**38 live tables** (+ `alembic_version`). `backend/models/__init__.py` contains unrelated Mongo-era
Pydantic classes (not ORM models, not imported anywhere).

`backend/db/base.py` (the module Alembic loads) imports all live models **except `Notification`**.

## Full Schema

Notation: `col: TYPE, NULL|NOT NULL, default` — `FK→table.col (ondelete)`.

### organizations
File: `backend/models/organization.py`
Columns:
- `name: String, NOT NULL`
- `slug: String, NOT NULL, UNIQUE` (indexed)
- `logo_url: String, NULL`
- `accent_color: String, NOT NULL, default "#3B82F6"` (seed uses `#0F172A`)
- `address, phone, email, website: String, NULL`
- `is_active: Boolean, NOT NULL, default true`
- `bank_details: JSON, NULL` — `{bank_name, account_name, account_number, branch, swift_code}`

Relationships: none declared (org_id on children is filter-only).
Indexes: `ix_organizations_slug` (unique), `ix_organizations_org_id`.
Notes: for the organization row, `org_id == id` (seed sets it to itself). Shown on printed invoices
(bank details) and used for UI accent color.

### users
File: `backend/models/auth.py`
Columns:
- `email: String, NOT NULL, UNIQUE` (**globally** unique, indexed)
- `password_hash: String, NOT NULL` (bcrypt)
- `first_name, last_name: String, NOT NULL`
- `role: Enum user_role, NOT NULL` — admin | director | hr | zone_manager | manager | supervisor | guard | viewer
- `is_active: Boolean, NOT NULL, default true`
- `last_login: timestamptz, NULL`
- `employee_id: UUID, NULL` — FK→employees.id (no ondelete)

Relationships: `employee` (Employee), `refresh_tokens` (cascade delete-orphan).
Indexes: `ix_users_email` (unique), `ix_users_org_id`.
Notes: only `admin, director, hr, zone_manager` are offered in the UI; `manager/supervisor/guard/viewer`
are legacy. The users router enforces "one user per employee" and case-insensitive email uniqueness
per org (application-level).

### roles
File: `backend/models/auth.py`
Columns: `name: String NOT NULL`, `description: String NULL`, `permissions: JSON NOT NULL default []`,
`is_system: Boolean NOT NULL default false`.
Indexes: `ix_roles_org_id`.
Notes: unused ("future use"). Nothing reads or writes it.

### refresh_tokens
File: `backend/models/auth.py`
Columns:
- `user_id: UUID, NOT NULL` — FK→users.id (CASCADE), indexed
- `token: String, NOT NULL, UNIQUE`, indexed (the full JWT string)
- `expires_at: timestamptz, NOT NULL`, indexed
- `is_revoked: Boolean, NOT NULL, default false`

Notes: a row is inserted on every login; logout revokes all of a user's rows. Rows are never pruned.

### employees
File: `backend/models/employee.py`
Columns:
- `employee_id: String, NOT NULL`, indexed — human code `EMP0001` (not unique in DB)
- `guard_no: String, NULL`, indexed — `G0001` (not unique in DB)
- `profile_photo: String, NULL` — legacy local file path
- `photo_path: String, NULL` — GCS object path (current)
- `first_name: String, NOT NULL`; `middle_name: String, NULL`; `last_name: String, NOT NULL`
- `gender: Enum gender, NULL`; `date_of_birth: Date, NULL`; `marital_status: Enum marital_status, NULL`
- `nationality: String, NULL` (required by the create API)
- `nin: String, NULL` — 20-digit National ID (validated on create only)
- `phone_1, phone_2: String, NULL` (phone_1 required by create API; Tanzanian format)
- `email: String, NULL`
- `physical_address: String, NOT NULL` (min 5 chars on create)
- `region: String, NULL` — legacy free-text region
- `region_id: UUID, NULL` — FK→regions.id (SET NULL), indexed — drives zone scoping
- `postal_address: String, NULL` — retired
- `education_background, job_title, notes: String, NULL` (job_title required by create API; `"Zone Manager"` title is required to be a zone manager in `zone_managers`)
- `employee_type: Enum employee_type, NOT NULL, default guard`, indexed — guard | staff (security guard vs. admin staff). Added by `289a5091ff2e_add_employee_type`, which backfilled existing rows: `job_title ILIKE '%guard%' / '%security%' / '%watchman%'` → guard, everything else (incl. NULL job_title) → staff. Users correct it via the edit form.
  Both API and database defaults are `guard`; explicit edits are preserved. List type filters do not change the headline counts: `total_active`, `total_guards` and `total_staff` count active/rehired employees within the caller's scope. `unallocated_guards` excludes staff.
- `employment_status: Enum employment_status, NOT NULL, default ACTIVE` — active | inactive | terminated | on_leave | resigned | absconded | rehired
- `hire_date, termination_date: Date, NULL`
- `total_employment_periods: Integer, NOT NULL, default 1`
- `original_hire_date: Date, NULL`
- `current_period_id: UUID, NULL` — FK→employment_periods.id (SET NULL, `use_alter`, name `fk_employee_current_period`)
- `current_site_id: UUID, NULL` — FK→sites.id (SET NULL)
- `availability_status: Enum availability_status, NOT NULL, default available` — available | allocated

Relationships: user, bank_accounts*, referees*, next_of_kin*, contracts*, documents*,
employment_history*, payrolls*, zone_manager_assignments*, employment_periods_list* (\*cascade
delete-orphan — deleting an employee deletes all of these), region_obj, current_period, current_site,
site_allocations, transfers.
Indexes: `ix_employees_org_id`, `ix_employees_employee_id`, `ix_employees_guard_no`,
`ix_employees_region_id`, `ix_employees_employment_status`, `ix_employees_availability_status`, `ix_employees_employee_type`,
`ix_employees_org_id_employment_status`, `ix_employees_org_id_availability_status`.
Notes: `availability_status` + `current_site_id` are denormalized mirrors of the active row in
`employee_site_allocations` and are maintained by allocations/sites/offboard code.

### employee_bank_accounts
File: `backend/models/employee.py`
Columns: `employee_id: UUID NOT NULL` FK→employees.id (CASCADE) indexed; `bank_name: String NOT NULL`;
`bank_branch: String NULL`; `account_name: String NOT NULL`; `account_number: String NOT NULL`.
Indexes: `ix_employee_bank_accounts_org_id`, `ix_employee_bank_accounts_employee_id`.
Notes: multiple per employee allowed; reports use the first one returned.

### employee_referees
File: `backend/models/employee.py`
Columns: `employee_id` FK→employees.id (CASCADE) indexed; `full_name: String NOT NULL`;
`referee_relationship: VARCHAR enum relationship NOT NULL` (father…other, lowercase);
`phone_number: String NOT NULL`; `alternate_phone: String NULL`; `id_type: Enum id_type NOT NULL`;
`id_number: String NOT NULL`; `id_softcopy_file: String NULL`; `address: String NOT NULL`;
`occupation: String NOT NULL`; `notes: String NULL`.
Indexes: `ix_employee_referees_org_id`, `ix_employee_referees_employee_id`.

### employee_next_of_kin
File: `backend/models/employee.py`
Columns: `employee_id` FK→employees.id (CASCADE) indexed; `full_name: String NOT NULL`;
`kin_relationship: VARCHAR enum relationship NOT NULL`; `phone_1: String NOT NULL`; `phone_2: String NULL`;
`address: String NOT NULL`; `occupation: String NULL` (added by `b9f3b1c2d4e5`; API requires it);
`id_type: Enum id_type_nok NOT NULL`; `id_number: String NOT NULL`; `id_softcopy_file, notes: String NULL`.
Indexes: `ix_employee_next_of_kin_org_id`, `ix_employee_next_of_kin_employee_id`.

### employee_contracts
File: `backend/models/employee.py`
Columns:
- `employee_id: UUID NOT NULL` FK→employees.id (CASCADE), indexed
- `contract_number: String NOT NULL`, indexed — `CON0001` (not unique in DB)
- `contract_type: Enum contract_type, NULL` — set to NULL by the contracts router; legacy endpoint writes it
- `start_date: Date NOT NULL`; `end_date: Date NULL` (auto = start + duration months)
- `duration_months: Integer NULL` (3 or 6 via contracts router; 1–24 for extensions)
- `probation_months: Integer NULL`; `salary_amount: Float NULL`
- `job_title_on_contract, workstation_site: String NULL`
- `signed_date: Date NULL`; `employee_signed, employer_signed: Boolean NOT NULL default false`
- `contract_document_file: String NULL` (unused); `notes: Text NULL`
- `status: Enum contract_status NOT NULL default ACTIVE` — draft | active | expired | terminated | mutual_termination
- `termination_reason: Text NULL`; `termination_date: Date NULL`
- `terminated_by: UUID NULL` FK→users.id (SET NULL)
- `auto_expired: Boolean NOT NULL default false`
- `superseded_by: UUID NULL` FK→employee_contracts.id (SET NULL)
- `extended_from_id: UUID NULL` FK→employee_contracts.id (SET NULL), indexed
- `is_extension: Boolean NOT NULL default false`

Indexes: `ix_employee_contracts_org_id`, `ix_employee_contracts_employee_id`,
`ix_employee_contracts_contract_number`, `ix_employee_contracts_status`,
`ix_employee_contracts_end_date`, `ix_employee_contracts_employee_id_status`,
`ix_employee_contracts_extended_from_id`.
Notes: "one ACTIVE contract per employee" is enforced in application code only (no partial unique
index). Several code paths call `scalar_one_or_none()` on the active contract and will raise
`MultipleResultsFound` (HTTP 500) if two ever exist.

### employee_documents
File: `backend/models/employee.py`
Columns:
- `employee_id` FK→employees.id (CASCADE), indexed
- `document_type: String NOT NULL` — national_id | referee_id | next_of_kin_id | contract | certificate | disciplinary_letter | other (validated on GCS upload)
- Legacy: `name: String NULL`, `file_url: String NULL`, `expiry_date: Date NULL`
- GCS: `title: String NULL`, `original_filename: String NULL`, `gcs_path: String NULL` (object path, never a URL),
  `file_size_bytes: Integer NULL`, `mime_type: String NULL`,
  `uploaded_by: UUID NULL` FK→users.id (SET NULL), `uploaded_at: timestamptz NULL`
- `notes: String NULL`

Indexes: `ix_employee_documents_org_id`, `ix_employee_documents_employee_id`.
Notes: the list endpoint only returns rows with `gcs_path IS NOT NULL`. `document_type =
'disciplinary_letter'` drives the report's `has_disciplinary` filter.

### employment_history
File: `backend/models/employee.py`
Columns: `employee_id` FK (CASCADE) indexed; `employer_name: String NOT NULL`; `job_title: String NOT NULL`;
`start_date: Date NOT NULL`; `end_date: Date NULL`; `reason_for_leaving, reference_contact, notes: String NULL`.
Notes: *previous* employers (before joining). API field names differ: `employer`↔`employer_name`,
`position`↔`job_title`, `responsibilities`↔`notes`.

### employment_periods
File: `backend/models/employee.py`
Columns: `employee_id` FK→employees.id (CASCADE) indexed; `period_number: Integer NOT NULL`;
`start_date: Date NOT NULL`; `end_date: Date NULL`; `departure_reason: Enum departure_reason NULL`
(resigned | terminated | contract_expired | absconded | other); `departure_notes: Text NULL`;
`rehire_date: Date NULL`; `rehired_by: UUID NULL` FK→users.id (SET NULL);
`status: String NOT NULL default 'active'` (active | ended).
Indexes: `ix_employment_periods_org_id`, `ix_employment_periods_employee_id`.
Notes: migration `f1a2b3c4d5e6` back-filled period 1 for employees that existed then. **New employees
do not get a period row on creation** (only rehire creates one).

### employee_status_history
File: `backend/models/employee.py` (`EmployeeStatusHistory`) · Migration `a7c1e9d3b5f2`
Append-only audit log of every `employees.employment_status` transition.
Columns: `employee_id` FK→employees.id (CASCADE) indexed; `previous_status: String NULL` (lowercase value; NULL on the
first record); `new_status: String NOT NULL` (lowercase value, e.g. active | resigned | rehired | inactive);
`changed_by: UUID NULL` FK→users.id (SET NULL) — **NULL = system** (contract auto-expiry); `changed_at: DateTime(tz)
NOT NULL default now()` indexed; `reason: Text NULL`; `notes: Text NULL`; `employment_period_number: Integer NULL`.
Indexes: `ix_employee_status_history_org_id`, `_employee_id`, `_changed_at`.
Written by `services/employee_status.log_status_change` (adds to the session, **no commit**; the caller's commit keeps
it atomic with the status change). Called from: `POST /employees` (null → active), `/offboard`
(reason = departure_reason, notes = departure_notes), `/rehire` (notes = rehire notes, period = new number),
`PUT /employees/{id}` (only when `employment_status` actually changes), `run_contract_expiry_check` in `server.py`
and `POST /contracts/run-expiry-check` (active → inactive, "Contract expired automatically", changed_by NULL).
Backfill: one row per employee, `previous_status` NULL, `new_status` = current status, `changed_at = employees.created_at`,
`reason = 'Initial record (backfill)'`, `employment_period_number = total_employment_periods`.
Notes: status changes made by other code paths (e.g. direct SQL, future endpoints) are not logged unless they call the helper.

### clients
File: `backend/models/client.py`
Columns: `client_id: String NOT NULL` indexed (`CLT0001`); `client_name: String NOT NULL`;
`contact_person, phone_1, phone_2, email, billing_email, address: String NULL` (API requires
contact_person, phone_1, address); `status: Enum client_status NOT NULL default ACTIVE` (active |
inactive | prospect); `notes: String NULL`.
Relationships: `sites` (**cascade delete-orphan**), `invoices`, `payments`.
Indexes: `ix_clients_org_id`, `ix_clients_client_id`.

### sites
File: `backend/models/site.py`
Columns:
- `site_id: String NOT NULL` indexed (`SITE001` — 3-digit padding)
- `client_id: UUID NOT NULL` FK→clients.id (CASCADE), indexed
- `region_id: UUID NULL` FK→regions.id (SET NULL), indexed — determines the site's zone
- `site_name: String NOT NULL`
- `region, district, ward, address, contact_person, contact_phone, notes: String NULL` (`region` is legacy text)
- `status: Enum site_status NOT NULL default ACTIVE` — active | inactive | under_review
- `deactivation_status: String NULL` — pending_approval | approved | NULL (rejected clears it)
- `deactivation_requested_by: UUID NULL` FK→users.id (SET NULL); `deactivation_requested_at: timestamptz NULL`
- `deactivation_reason: Text NULL`
- `deactivation_approved_by: UUID NULL` FK→users.id (SET NULL); `deactivation_approved_at: timestamptz NULL`

Relationships: client, region_obj, allocations.
Indexes: `ix_sites_org_id`, `ix_sites_client_id`, `ix_sites_site_id`, `ix_sites_region_id`,
`ix_sites_status`, `ix_sites_org_id_status`.

### zones
File: `backend/models/zone.py`
Columns: `zone_name: String NOT NULL`; `notes: Text NULL`; `status: VARCHAR enum zone_status NOT NULL default ACTIVE` (active | inactive).
Relationships: regions (cascade delete-orphan), managers (cascade delete-orphan), payrolls.
Indexes: `ix_zones_org_id`.
Notes: top of the hierarchy Zone → Region → Site/Employee. Deleting a zone is blocked if it has regions.

### zone_managers
File: `backend/models/zone.py`
Columns: `zone_id` FK→zones.id (CASCADE) indexed; `employee_id` FK→employees.id (CASCADE) indexed;
`assigned_date: Date NOT NULL`; `end_date: Date NULL`; `active: Boolean NOT NULL default true`.
Indexes: `ix_zone_managers_zone_id`, `ix_zone_managers_employee_id`.
Notes: **display-only** record linking an *employee* (job title must be exactly `"Zone Manager"`) to a
zone. It does **not** grant any access — access scoping uses `user_zone_assignments`.

### regions
File: `backend/models/zone.py`
Columns: `zone_id: UUID NOT NULL` FK→zones.id (**RESTRICT**) indexed; `region_name: String NOT NULL`;
`region_code: String(4) NULL` (2-4 uppercase letters, CHECK `ck_regions_region_code`; added in `c9e1a3b5d7f2`);
`notes: Text NULL`; `status: VARCHAR enum region_status NOT NULL default ACTIVE`.
Relationships: zone, employees, sites, transfers_from.
Indexes: `ix_regions_org_id`, `ix_regions_zone_id`, partial unique `uq_regions_org_region_code (org_id, region_code) WHERE region_code IS NOT NULL`.
Notes: `region_code` is the series part of asset unit codes. API rules: set/changed by admin/director/hr only, immutable once any
`asset_units`/`asset_unit_counters` row uses it, never reusable by another region.
Notes: a region belongs to exactly one zone at a time; moving it (transfer) moves all its employees
and sites to the new zone implicitly. Existing `daily_logs.zone_id`, `employee_site_allocations.zone_id`
and `payrolls.zone_id` are snapshots and are **not** updated on transfer.

### region_transfers
File: `backend/models/zone.py`
Columns: `region_id` FK→regions.id (CASCADE) indexed; `from_zone_id, to_zone_id: UUID NULL` FK→zones.id
(SET NULL); `transferred_date: Date NOT NULL`; `transferred_by: UUID NULL` (no FK); `notes: Text NULL`.
Notes: audit log only.

### user_zone_assignments
File: `backend/models/user_zone_assignment.py`
Columns: `user_id` FK→users.id (CASCADE) indexed; `zone_id` FK→zones.id (CASCADE) indexed;
`assigned_date: Date NOT NULL`; `assigned_by: UUID NULL` FK→users.id (SET NULL);
`status: String NOT NULL default 'active'` (active | inactive).
Indexes: `ix_uza_user_id`, `ix_uza_zone_id`, `ix_uza_org_id`, `ix_user_zone_assignments_status`,
`ix_user_zone_assignments_user_id_status`.
Notes: **source of truth for zone scoping**. Replacing a user's zones sets old rows to `inactive` and
inserts new `active` rows (history kept).

### employee_site_allocations
File: `backend/models/allocation.py`
Columns: `employee_id` FK→employees.id (CASCADE) indexed; `site_id` FK→sites.id (CASCADE) indexed;
`zone_id: UUID NULL` FK→zones.id (SET NULL) indexed (snapshot of the site's zone at allocation time);
`allocated_by: UUID NULL` FK→users.id (SET NULL); `start_date: Date NOT NULL`; `end_date: Date NULL`;
`status: String NOT NULL default 'active'` (active | ended | cancelled); `notes: Text NULL`.
Indexes: **unique** `uq_esa_one_active_per_employee` (`employee_id`) WHERE `status = 'active'`; `ix_esa_employee_id`, `ix_esa_site_id`, `ix_esa_org_id`, `ix_esa_status`,
`ix_esa_site_id_status`, `ix_esa_employee_id_status`.
Notes: at most one `active` row per employee, enforced by the partial unique index since `f3a6c8e1b5d9`. `end_date` is inclusive;
a `cancelled` row has `end_date` = `start_date` − 1, so it covers no day. An `ended` row may have a future `end_date` (scheduled).

### guard_transfers
File: `backend/models/allocation.py`
Columns: `employee_id` FK (CASCADE) indexed; `from_site_id, to_site_id: UUID NULL` FK→sites.id
(SET NULL); `transfer_date: Date NOT NULL`; `transferred_by: UUID NULL` FK→users.id (SET NULL);
`reason: Text NULL`; `status: String NOT NULL default 'completed'`.
Indexes: `ix_gt_employee_id`, `ix_gt_org_id`.

### payrolls
File: `backend/models/payroll.py`
Columns: `payroll_id: String NOT NULL` indexed (`PAY0001`, not unique); `payroll_month: String NOT NULL`
indexed (`YYYY-MM`); `employee_id` FK→employees.id (CASCADE) indexed; `zone_id: UUID NULL` FK→zones.id
(SET NULL) indexed; `base_salary: Float NOT NULL`; `allowances, deductions, overtime: Float NOT NULL
default 0`; `net_pay: Float NOT NULL` (= base + allowances + overtime − deductions, computed in router);
`status: Enum payroll_status NOT NULL default DRAFT` (draft | pending | approved | paid | cancelled);
`notes: String NULL`.
Constraints: `uq_payroll_employee_month (org_id, employee_id, payroll_month)`.
Indexes: `ix_payrolls_org_id`, `ix_payrolls_payroll_id`, `ix_payrolls_payroll_month`,
`ix_payrolls_employee_id`, `ix_payrolls_zone_id`.

### invoices
File: `backend/models/invoice.py`
Columns: `invoice_id: String NOT NULL` indexed (`INV0001`); `client_id` FK→clients.id (CASCADE) indexed;
`issue_date, due_date: String NOT NULL` (**strings** `YYYY-MM-DD`); `status: Enum invoice_status NOT NULL
default DRAFT` (draft | sent | paid | overdue | cancelled); `notes: String NULL`;
`grand_total: Float NOT NULL default 0` (sum of site subtotals, computed in router).
Relationships: client, sites (cascade delete-orphan), payment_allocations (cascade delete-orphan).
Indexes: `ix_invoices_org_id`, `ix_invoices_client_id`, `ix_invoices_invoice_id`.

### invoice_sites
Columns: `invoice_id` FK→invoices.id (CASCADE) indexed; `site_id` FK→sites.id (CASCADE) indexed;
`site_name: String NOT NULL` (denormalized snapshot); `subtotal: Float NOT NULL default 0`.
Relationships: invoice, site, items (cascade delete-orphan).
Indexes: `ix_invoice_sites_org_id`, `_invoice_id`, `_site_id`.

### invoice_items
Columns: `invoice_site_id` FK→invoice_sites.id (CASCADE) indexed; `invoice_id` FK→invoices.id (CASCADE)
indexed; `item_type: Enum item_type NOT NULL` (guard | asset); `description: String NOT NULL`;
`quantity: Float NOT NULL`; `rate: Float NOT NULL`; `amount: Float NOT NULL` (= round(quantity × rate, 2)).
Indexes: `ix_invoice_items_org_id`, `_invoice_id`, `_invoice_site_id`.

### payments
Columns: `client_id` FK→clients.id (CASCADE) indexed; `amount: Float NOT NULL`;
`payment_date: timestamptz NOT NULL`; `payment_method: String NOT NULL` (free text: bank_transfer |
check | cash | card …); `reference_number: String NULL`; `status: Enum payment_status NOT NULL default
COMPLETED` (pending | completed | failed | refunded); `notes: String NULL`.
Indexes: `ix_payments_org_id`, `ix_payments_client_id`.

### payment_allocations
Columns: `payment_id` FK→payments.id (CASCADE) indexed; `invoice_id` FK→invoices.id (CASCADE) indexed;
`amount: Float NOT NULL`.
Indexes: `ix_payment_allocations_org_id`, `_payment_id`, `_invoice_id`.
Notes: nothing validates that allocations sum to ≤ payment amount or updates invoice status.

### asset_types
File: `backend/models/inventory.py`
Columns: `type_name: String NOT NULL`; `description: String NULL`; `is_custom: Boolean NOT NULL default
true` (seeded types are `false`); `status: String NOT NULL default 'active'` (active | inactive).
Indexes: `ix_asset_types_org_id`.
Notes: delete blocked while any inventory item references the type.

### stores
Columns: `store_name: String NOT NULL`; `location, address, phone, notes: String NULL`;
`manager_id: UUID NULL` FK→employees.id (SET NULL); `status: String NOT NULL default 'active'`.
`region_id: UUID NULL` FK→regions.id (**RESTRICT**) indexed (added in `c9e1a3b5d7f2`; NULL = central store).
Indexes: `ix_stores_org_id`, `ix_stores_region_id`, partial unique `uq_stores_org_region (org_id, region_id) WHERE region_id IS NOT NULL`.
Notes: since `c9e1a3b5d7f2` an org can have **one store per region plus one optional central store (no region)**. "One
central store" is enforced by the API only (409), not by a DB index, because existing data was not known to satisfy it.
The seeded/legacy store has `region_id NULL` = the central store. The legacy singleton endpoints (`/store`,
`inventory` create without `store_id`) pick the **oldest** store (`ORDER BY created_at, id`). Stores are created and
edited through `/api/stores` (seed script no longer the only path, KI-38 closed). A store's zone is `regions.zone_id`;
a regionless store is outside every zone.

### inventory_items
Columns: `store_id` FK→stores.id (CASCADE) indexed; `asset_type_id` FK→asset_types.id (**RESTRICT**)
indexed; `item_name: String NOT NULL`; `description: String NULL`; `unit_cost: Float NULL`;
`current_count: Integer NOT NULL default 0`; `issued_count: Integer NOT NULL default 0`;
`written_off_count: Integer NOT NULL default 0`; `notes: Text NULL`;
`status: String NOT NULL default 'active'` (active | inactive);
`short_code: String(4) NULL` (2-4 uppercase letters, CHECK `ck_inventory_items_short_code`);
`tracking_mode: String NOT NULL server_default 'bulk'` (`individual` | `bulk`, CHECK `ck_inventory_items_tracking_mode`).
Indexes: `ix_inventory_items_org_id`, `_store_id`, `_asset_type_id`, partial unique
`uq_inventory_items_org_short_code (org_id, short_code) WHERE short_code IS NOT NULL`.
Notes: stock model — `current_count` = units owned (including those issued out);
`available = current_count − issued_count`; `total_value = unit_cost × current_count`.
`short_code`/`tracking_mode` were added in `c9e1a3b5d7f2`. `inventory_items` is per store, so `short_code` uniqueness is a
partial unique index (one catalog row per code); for an individual item `store_id` is only the row's original owner,
the location of each unit is `asset_units.store_id`. **Individual items keep their count fields at 0**; `GET /store`
therefore skips individual items in its count-based sums and adds their units from `asset_units` instead (Phase 3, KI-49 closed).

### asset_units
File: `backend/models/inventory.py` (migration `c9e1a3b5d7f2`). One physical, individually tracked unit.
Columns: base columns (`id`, `org_id`, `created_at`, `updated_at`, `created_by`); `item_id` FK→inventory_items.id (**RESTRICT**)
indexed; `store_id` FK→stores.id (**RESTRICT**) indexed; `series_region_code: String(4) NOT NULL`; `unit_code: String NOT NULL`
(`SHORT-REGION-0001`, 4-digit serial growing to 5 after 9999); `serial_no: Integer NOT NULL` (numeric part of the code);
`status: String NOT NULL default 'in_store'` (in_store | issued | damaged | lost | absconded | written_off; Phase 2 transitions: in_store → issued → in_store/damaged/lost/absconded, lost/absconded → in_store/damaged (recovery), in_store/damaged/lost/absconded → written_off; CHECK
`ck_asset_units_status`); `condition: String NOT NULL default 'good'` (good | fair | poor, validated in the API);
`holder_type: String NULL` (employee | site), `holder_id: UUID NULL` (no FK, polymorphic; set while `issued`, kept while `absconded`, NULL otherwise); `issue_date: Date NULL` (added in `d5b8e1f3a7c4`: the client-local issue date, kept while issued/lost/absconded, cleared when back in the store or written off);
`size, manufacturer_serial: String NULL`; `purchase_date: Date NULL`; `unit_cost: Numeric(14,2) NULL`;
`replaces_unit_id: UUID NULL` self-FK (**RESTRICT**); `generation: Integer NOT NULL default 1` (CHECK `>= 1`).
Indexes/constraints: `ix_asset_units_org_id/_item_id/_store_id/_status`, `ix_asset_units_holder (holder_type, holder_id)`, `ix_asset_units_item_status (item_id, status)` (`d5b8e1f3a7c4`, derived counts),
**partial unique `uq_asset_units_org_code_live (org_id, unit_code) WHERE status <> 'written_off'`** (one live unit per code),
`uq_asset_units_org_code_generation (org_id, unit_code, generation)`, partial unique `uq_asset_units_replaces (replaces_unit_id)
WHERE NOT NULL` (a unit is replaced only once).
Notes: a written-off unit's code can be reused by a replacement (same code, `generation + 1`, `replaces_unit_id` set).
**History keys on `asset_units.id`, never on `unit_code`.** Rows are never deleted.

### asset_unit_counters
Columns: composite PK `(org_id, item_id, region_code)`; `item_id` FK→inventory_items.id (RESTRICT); `last_serial: BigInteger NOT NULL
default 0`; `updated_at`.
Notes: serials are allocated by **one atomic statement** (`INSERT … ON CONFLICT (org_id,item_id,region_code) DO UPDATE SET
last_serial = last_serial + :n RETURNING last_serial`, see `utils/asset_units.allocate_serial_block`). Never max+1. The row
lock serializes concurrent registrations of the same series until commit; a rollback rolls the counter back (no gaps).
Replacements do not touch the counter.

### asset_unit_events
Columns: `id`, `org_id` (indexed), `unit_id` FK→asset_units.id (RESTRICT, indexed), `event_type: String NOT NULL`
(registered | replacement_registered | replaced | issued | returned | marked_lost | absconded | recovered | written_off; no CHECK), `event_date: Date NULL`, `condition: String NULL` (exact return condition good|fair|poor|damaged|lost), `cross_region: Boolean NULL` (set on `issued`), `from_status, to_status: String NULL`,
`holder_type, holder_id` (snapshot), `store_id` FK→stores.id (RESTRICT) NULL, `actor_id` FK→users.id (SET NULL) NULL,
`notes: Text NULL`, `created_at` (default now()).
Notes: append-only history (no `updated_at`).

### inventory_transactions
Columns: `item_id` FK→inventory_items.id (CASCADE) indexed; `transaction_type: String NOT NULL`
(receive | issue | return | write_off | adjustment); `quantity: Integer NOT NULL`;
`direction: String NOT NULL` (in | out); `reference_type: String NULL` (employee | site | supplier |
adjustment); `reference_id: UUID NULL`; `reference_name: String NULL`; `issued_by: UUID NULL`
FK→employees.id (SET NULL); `transaction_date: Date NOT NULL`; `notes: Text NULL`.
Indexes: `ix_inventory_transactions_org_id`, `_item_id`.
Notes: append-only ledger; every stock movement writes one row.

### inventory_issuances
Columns:
- `item_id` FK→inventory_items.id (CASCADE) indexed
- `issued_to_type: String NOT NULL` (employee | site); `issued_to_id: UUID NULL` (no FK — polymorphic)
- `issued_to_name: String NOT NULL` (snapshot)
- `quantity_issued: Integer NOT NULL`; `quantity_returned: Integer NOT NULL default 0`
- `issue_date: Date NOT NULL`; `expected_return_date, actual_return_date: Date NULL`
- `issue_condition: String NOT NULL` (good | fair | poor); `return_condition: String NULL` (good | fair | poor | damaged | lost)
- `issued_by, return_received_by: UUID NULL` FK→employees.id (SET NULL)
- `status: String NOT NULL default 'active'` (active | partially_returned | fully_returned | lost)
- `notes: Text NULL`
- `absconded: Boolean NOT NULL default false`; `absconded_notes: Text NULL`
- `return_status: String NOT NULL default 'pending'` (pending | partially_returned | fully_returned | lost | absconded)

Indexes: `ix_inventory_issuances_org_id`, `_item_id`.
Migration `b94c3a7e102d` adds `ix_inventory_issuances_recipient` (`issued_to_type`, `issued_to_id`),
`ix_inventory_issuances_item_return_status` (`item_id`, `return_status`), and
`ix_inventory_issuances_issue_date` (`issue_date`), skipping existing equivalent indexes.
These target the live `inventory_issuances` table, not the dropped legacy `asset_issuances` table.
Migration applied to the configured PostgreSQL database on 2026-09-29; verified revision
`b94c3a7e102d` and all three indexes via the database catalog.
Notes: `status` and `return_status` are two overlapping status fields. `return_status` is only kept in
sync by the employee bulk-return and offboard flows, **not** by `POST /issuances/{id}/return`. The
reliable "still outstanding" test is `quantity_returned < quantity_issued`.

### guard_kit_items
Columns: `item_id` FK→inventory_items.id (**RESTRICT**) indexed; `item_name: String NOT NULL`
(snapshot); `is_required: Boolean NOT NULL default true`; `notes: Text NULL`.
Constraints (DB only, from migration `fd2e9b24cce8`): `uq_guard_kit_items_org_item (org_id, item_id)` —
not declared on the model.
Indexes: `ix_guard_kit_items_org_id`, `ix_guard_kit_items_item_id`.

### written_off_register
Columns: `item_id` FK→inventory_items.id (CASCADE) indexed; `quantity: Integer NOT NULL`;
`write_off_date: Date NOT NULL`; `reason: String NOT NULL` (damaged | lost | expired | obsolete | other |
absconded); `reason_details: Text NOT NULL`; `written_off_by: UUID NULL` FK→users.id (SET NULL);
`approved_by: UUID NULL` FK→users.id (SET NULL); `reference_issuance_id: UUID NULL`
FK→inventory_issuances.id (SET NULL).
Indexes: `ix_written_off_register_org_id`, `_item_id`.

### notifications
File: `backend/models/notification.py`
Columns: `user_id` FK→users.id (CASCADE) indexed; `type: String NOT NULL`
(site_deactivation_request | site_deactivation_approved | site_deactivation_rejected);
`title: String NOT NULL`; `message: Text NOT NULL`; `reference_type: String NULL` (site);
`reference_id: UUID NULL`; `action_url: String NULL` (frontend route, e.g. `/sites/<id>`);
`is_read: Boolean NOT NULL default false`; `requires_action: Boolean NOT NULL default false`.
Indexes: `ix_notifications_user_id`, `ix_notifications_org_id`.
Notes: not imported in `db/base.py` (Alembic autogenerate would not see it).

### sms_campaigns
File: `backend/models/sms.py`. One bulk SMS send (Beem). Migration `e7a2c4f6b8d0`.
Columns (plus base id/org_id/created_at/updated_at/created_by): `name: String NOT NULL`; `message: Text NOT NULL` (template,
placeholders unrendered); `status: String NOT NULL default 'queued'` (draft | queued | sending | sent | partial | failed | cancelled;
`draft` is reserved, Part 1 never creates it); `recipient_count: Integer NOT NULL default 0`; `segments: Integer NOT NULL default 0`
(total SMS parts across all messages); `scheduled_at: timestamptz NULL` (NULL = send now); `sent_at: timestamptz NULL` (processing
finished); `provider_invalid_count: Integer NOT NULL default 0` (sum of Beem `invalid` counts, which Beem does not attribute to numbers);
`cancelled_at: timestamptz NULL`; `cancelled_by: UUID NULL` FK→users.id (SET NULL).
Indexes: `ix_sms_campaigns_org_id`, `ix_sms_campaigns_org_created` (org_id, created_at DESC).

### sms_messages
File: `backend/models/sms.py`. One recipient of a campaign.
Columns: `campaign_id` FK→sms_campaigns.id (CASCADE); `recipient_type: String NOT NULL` (employee | client | manual);
`recipient_id: UUID NULL` (employees.id / clients.id, no FK; NULL for manual); `name: String NULL` (snapshot); `phone: String NOT NULL`
(normalised `255XXXXXXXXX`); `rendered_text: Text NOT NULL`; `segments: Integer NOT NULL default 1`; `status: String NOT NULL default
'pending'` (pending | sent | failed | delivered; `delivered` is reserved for delivery reports, Part 3); `provider_message_id: String NULL`
(Beem `request_id`, shared by every row of one provider request); `error: Text NULL`; `attempted_at: timestamptz NULL` (set and
committed before the provider call; a row with it set is never sent again); `sent_at: timestamptz NULL`.
Indexes: `ix_sms_messages_org_id`, `ix_sms_messages_campaign_status` (campaign_id, status; also serves campaign_id lookups).

### daily_logs
File: `backend/models/daily_log.py`
Columns:
- `zone_id: UUID NULL` FK→zones.id (SET NULL), indexed — snapshot of the site's zone at creation
- `site_id: UUID NOT NULL` FK→sites.id (CASCADE), indexed
- `submitted_by: UUID NULL` FK→users.id (SET NULL), indexed — last submitter
- `log_date: Date NOT NULL`, indexed
- `submission_time: timestamptz NOT NULL default now()` — first creation time
- `morning_submitted, evening_submitted: Boolean NOT NULL default false`
- `morning_submitted_at, evening_submitted_at: timestamptz NULL`
- `log_status: String NOT NULL default 'incomplete'` — complete | morning_only | evening_only | incomplete
- `overall_status: String NOT NULL default 'normal'` — normal | incident | critical
- `notes: Text NULL`

Constraints: `uq_daily_logs_org_site_date (org_id, site_id, log_date)` — one log per site per day.
Relationships: attendance, incidents (both cascade delete-orphan).
Indexes: `ix_daily_logs_org_id`, `ix_daily_logs_site_id`, `ix_daily_logs_zone_id`,
`ix_daily_logs_log_date`, `ix_daily_logs_submitted_by`, `ix_daily_logs_site_id_log_date`.
List indexes added by `a83b2f6d901c_add_daily_log_indexes`:
- `ix_daily_logs_org_log_date (org_id, log_date DESC)`
- `ix_daily_logs_org_site_log_date (org_id, site_id, log_date DESC)`
- `ix_daily_logs_org_zone_log_date (org_id, zone_id, log_date DESC)`
- `ix_daily_logs_org_log_status (org_id, log_status)`

The existing `ix_daily_logs_submitted_by (submitted_by)` is retained; no redundant copy is added.

### daily_log_attendance
Columns: `log_id` FK→daily_logs.id (CASCADE) indexed; `employee_id: UUID NULL` FK→employees.id
(SET NULL) indexed; `employee_name: String NOT NULL` (snapshot); `guard_no: String NULL` (snapshot);
`shift_assignment: String NOT NULL default 'both'` (morning | evening | both);
`morning_status, evening_status: String NOT NULL default 'present'` (present | absent | late |
left_early | na); `morning_notes, evening_notes: Text NULL`.
Constraints: `uq_daily_log_attendance_employee (log_id, employee_id)`.
Indexes: `ix_dla_log_id (log_id)`, `ix_dla_employee_id`, `ix_dla_org_id`. The unique constraint `uq_daily_log_attendance_employee` supplies the `(log_id, employee_id)` B-tree index. Both requested access paths already exist and are reused by the list optimization.

### daily_log_incidents
Columns: `log_id` FK→daily_logs.id (CASCADE) indexed; `incident_type: String NOT NULL`
(guard_absent | theft | complaint | injury | misconduct | other — UI list, not validated);
`description: Text NOT NULL`; `severity: String NOT NULL default 'low'` (low | medium | high);
`reported_by: String NULL`.
Indexes: `ix_dli_log_id (log_id)`, `ix_dli_org_id`. The existing `log_id` index is reused by the list optimization.

### assets / asset_issuances (legacy — dropped)
`backend/models/asset.py` still defines `Asset` and `AssetIssuance`, but migration `d2e3f4a5b6c7`
dropped both tables. Only the unregistered `routers/assets.py` imports them. Do not use.

## Alembic Migrations

Location: `backend/alembic/versions/`. Linear chain (single head). File-name prefixes are not
chronological — follow `down_revision`.

| # | Revision | File | Date | What it does |
|---|---|---|---|---|
| 1 | `fc6820b147d4` | `initial_migration_all_tables` | 2026-03-19 | Creates 21 tables: organizations, users, roles, refresh_tokens, employees, employee_bank_accounts, employee_contracts, employee_documents, employee_next_of_kin, employee_referees, employment_history, clients, sites, assets, asset_issuances, payrolls, invoices, invoice_sites, invoice_items, payments, payment_allocations — with UPPERCASE native enum types. |
| 2 | `a1b2c3d4e5f6` | `add_zones_regions` | 2026-03-25 | Creates zones, regions, zone_managers, region_transfers; adds `employees.region`, `employees.region_id`, `sites.region_id`, `payrolls.zone_id` (+ FKs, indexes). |
| 3 | `b9f3b1c2d4e5` | `add_occupation_to_next_of_kin` | 2026-03-25 | Adds `employee_next_of_kin.occupation`. |
| 4 | `c1d2e3f4a5b6` | `contracts_termination_fields` | 2026-03-25 | Adds `MUTUAL_TERMINATION` to `contract_status`; adds notes, termination_reason, termination_date, terminated_by, auto_expired, superseded_by to employee_contracts; makes `contract_type` nullable. |
| 5 | `d2e3f4a5b6c7` | `replace_assets_with_inventory` | 2026-03-25 | Drops assets, asset_issuances and their enum types; creates asset_types, stores, inventory_items, inventory_issuances, written_off_register, inventory_transactions. |
| 6 | `e4f5a6b7c8d9` | `expand_user_roles_and_users_management` | 2026-03-25 | `ALTER TYPE user_role ADD VALUE IF NOT EXISTS` for DIRECTOR, HR, ZONE_MANAGER. |
| 7 | `e3f4a5b6c7d8` | `gcs_storage` | 2026-03-25 | Adds `employees.photo_path`; makes employee_documents.name/file_url nullable; adds title, original_filename, gcs_path, file_size_bytes, mime_type, uploaded_by, uploaded_at. (Docstring says "Revises d2e3…" but `down_revision` is `e4f5a6b7c8d9`.) |
| 8 | `f1a2b3c4d5e6` | `employment_periods` | 2026-05-07 | Adds lowercase resigned/absconded/rehired to `employment_status`; creates `departure_reason` enum and `employment_periods`; adds total_employment_periods, original_hire_date, current_period_id to employees; back-fills original_hire_date and a period #1 per existing employee. |
| 9 | `a2b3c4d5e6f7` | `site_allocations` | 2026-05-07 | Creates `availability_status` enum; adds `employees.current_site_id`, `employees.availability_status`; creates employee_site_allocations and guard_transfers. |
| 10 | `b3c4d5e6f7a8` | `user_zone_assignments` | 2026-05-08 | Creates user_zone_assignments. |
| 11 | `c4d5e6f7a8b9` | `daily_logs` | 2026-05-08 | Creates daily_logs, daily_log_attendance, daily_log_incidents (original single-shift design with `shift`, `status`, `notes` columns). |
| 12 | `d5e6f7a8b9c0` | `add_performance_indexes` | 2026-05-14 | Adds 15 indexes on employees, sites, employee_site_allocations, employee_contracts, user_zone_assignments, daily_logs(site_id, log_date). |
| 13 | `f2a3b4c5d6e7` | `add_uppercase_employee_status_values` | 2026-06-03 | Adds RESIGNED/ABSCONDED/REHIRED to `employment_status`. |
| 14 | `g3b4c5d6e7f8` | `add_uppercase_offboarding_enum_values` | 2026-06-03 | Adds AVAILABLE/ALLOCATED to `availability_status` and UPPERCASE labels to `departure_reason`. |
| 15 | `h4c5d6e7f8a9` | `add_asset_return_fields` | 2026-06-03 | Adds inventory_issuances.absconded, absconded_notes, return_status; back-fills return_status from status. |
| 16 | `i5d6e7f8a9b0` | `site_deactivation_and_notifications` | 2026-06-04 | Adds the six `sites.deactivation_*` columns (+ FKs to users); creates notifications. |
| 17 | `j6e7f8a9b0c1` | `add_contract_extension_fields` | 2026-06-06 | Adds employee_contracts.extended_from_id (+ index) and is_extension. |
| 18 | `k7f8a9b0c1d2` | `two_shift_daily_logs` | — | Converts daily logs to one log per site/day: adds morning/evening submitted flags + timestamps + log_status; adds shift_assignment, morning/evening status/notes to attendance; migrates old rows; drops daily_logs.shift, attendance.status/notes; adds unique constraints uq_daily_logs_org_site_date and uq_daily_log_attendance_employee. |
| 19 | `fd2e9b24cce8` | `guard_kit_items` | 2026-08-23 | Creates guard_kit_items with uq_guard_kit_items_org_item. |
| 20 | `a83b2f6d901c` | `add_daily_log_indexes` | 2026-09-29 | Adds four organization-scoped daily-log list indexes; retains existing submitter and child-table indexes. **Applied to Neon.** |
| 21 | `b94c3a7e102d` | `add_issuance_filter_indexes` | 2026-09-29 | Adds recipient, item/return-status, and issue-date indexes on inventory_issuances. **Applied to Neon.** |
| 22 | `289a5091ff2e` | `add_employee_type` | — | Adds required guard/staff enum, guard default, index, and job-title backfill. Verified applied on 2026-11-03. |
| 23 | `a7c1e9d3b5f2` | `add_employee_status_history` | 2026-11-03 | Creates `employee_status_history` (+3 indexes) and back-fills one "Initial record (backfill)" row per employee (idempotent). **Verified upgrade → downgrade -1 → upgrade on the Docker DB.** |
| 24 | `b8d2f0a4c6e1` | `add_user_site_assignments` | 2026-11-03 | Adds `SITE_MANAGER` to `user_role`, `roles.role_slug`, and `user_site_assignments`. Verified upgrade → downgrade -1 → upgrade on the Docker DB. Production verified at this head on 2026-11-04. |
| 25 | `c9e1a3b5d7f2` | `individual_asset_units` | 2026-11-05 | Individual asset tracking Phase 1 (expand-only): `regions.region_code`, `stores.region_id`, `inventory_items.short_code` + `tracking_mode` (default `bulk`), tables `asset_units`, `asset_unit_counters`, `asset_unit_events`, with the partial unique indexes and CHECKs described above. Verified upgrade → downgrade -1 → upgrade on the Docker DB. Verified applied to production Neon on 2026-12-17. |
| 26 | `d5b8e1f3a7c4` | `asset_unit_issue_return` | 2026-11-06 | Individual asset tracking Phase 2 (expand-only, all nullable): `asset_units.issue_date`, `asset_unit_events.event_date/condition/cross_region`, index `ix_asset_units_item_status`. Verified upgrade → downgrade -1 → upgrade on the Docker DB. Verified applied to production Neon on 2026-12-17. |
| 27 | `e6c9f2a4b8d1` | `guard_leave` | 2026-12-16 | Guard leave: `leave_types`, `leave_requests`, `leave_relievers` (see the section below). Verified applied to production Neon on 2026-12-17. |
| 28 | `e7a2c4f6b8d0` | `sms_campaigns` | 2026-12-16 | Bulk SMS (expand-only): tables `sms_campaigns`, `sms_messages` (see below). **Verified upgrade → downgrade -1 → upgrade on the Docker DB. Verified applied to production Neon on 2026-12-17.** |
| 29 | `e8b3d5f7a9c1` | `sms_settings` | 2026-12-17 | Adds nullable `organizations.sms_settings` JSON with encrypted Beem keys and sending controls. **Verified local upgrade/downgrade/upgrade and applied to production Neon on 2026-12-17.** |
| 30 | `f3a6c8e1b5d9` | `one_active_allocation` | 2026-12-31 | Partial unique index `uq_esa_one_active_per_employee`. Stops without changes and lists employees with more than one active allocation. **Current head. Verified upgrade → downgrade -1 → upgrade on the Docker DB; NOT applied to production.** |

Chain: `fc6820b147d4 → a1b2c3d4e5f6 → b9f3b1c2d4e5 → c1d2e3f4a5b6 → d2e3f4a5b6c7 → e4f5a6b7c8d9 →
e3f4a5b6c7d8 → f1a2b3c4d5e6 → a2b3c4d5e6f7 → b3c4d5e6f7a8 → c4d5e6f7a8b9 → d5e6f7a8b9c0 →
f2a3b4c5d6e7 → g3b4c5d6e7f8 → h4c5d6e7f8a9 → i5d6e7f8a9b0 → j6e7f8a9b0c1 → k7f8a9b0c1d2 → fd2e9b24cce8 → a83b2f6d901c → b94c3a7e102d → 289a5091ff2e → a7c1e9d3b5f2 → b8d2f0a4c6e1 → c9e1a3b5d7f2 → d5b8e1f3a7c4 → e6c9f2a4b8d1 → e7a2c4f6b8d0 → e8b3d5f7a9c1 → f3a6c8e1b5d9`.

Migration-writing conventions observed in this repo:
- Hand-written (not autogenerated) migrations with explicit revision ids.
- `ALTER TYPE … ADD VALUE` wrapped in `op.get_context().autocommit_block()`.
- Enum types created with `DO $$ BEGIN CREATE TYPE … EXCEPTION WHEN duplicate_object THEN null; END $$;`.
- Existing-object checks via `op.get_bind()` + inspector in several migrations to make them re-runnable.


### Daily log performance verification (2026-09-29)

Neon row counts before the change: `daily_logs=5472`, `daily_log_attendance=14432`,
`daily_log_incidents=733`.

For `SELECT * FROM daily_logs WHERE org_id = (SELECT id FROM organizations LIMIT 1)
ORDER BY log_date DESC LIMIT 50`, `EXPLAIN ANALYZE` execution time was **0.115 ms before**
and **0.119 ms after**. The plan changed from scanning `ix_daily_logs_log_date` with an
organization filter to using `ix_daily_logs_org_log_date` with an index condition.
The original base query was already fast; the main bottleneck was the unbounded list
and two additional database round trips per log.

The new joined summary query for 50 logs across all dates executed in **1.208 ms**,
below the 200 ms query target. These are database execution times, excluding network,
connection startup, and HTTP/browser rendering time. The list also runs a separate
filtered total-count query and, for scoped roles, a zone-assignment lookup.

### Site-manager schema additions — migration b8d2f0a4c6e1

- `user_role` adds uppercase `SITE_MANAGER` (API value `site_manager`).
- `roles.role_slug`: nullable String, indexed. Existing role records remain compatible. Startup seeds one system `site_manager` role per organization with the permissions from `middleware/permissions.py`. Existing roles still use inline authorization; the JSON is not a general permission engine.
- `user_site_assignments` (`models/user_site_assignment.py`): base columns + `user_id UUID NOT NULL FK users ON DELETE CASCADE`, `site_id UUID NOT NULL FK sites ON DELETE CASCADE`, `assigned_date Date NOT NULL`, `status String NOT NULL DEFAULT active` with active/inactive check. Indexes: org_id, user_id, site_id, `(org_id, user_id, status)`. Replacements retain inactive history.
- `events` (`models/event.py`): base columns + `site_id UUID NOT NULL FK sites ON DELETE CASCADE`, `title String(200) NOT NULL`, `description Text NOT NULL`, `event_date Date NOT NULL`, `status String NOT NULL DEFAULT open`. Indexes: org_id, site_id.
- Head `b8d2f0a4c6e1_add_user_site_assignments`, following `a7c1e9d3b5f2`. Upgrade skips existing tables/role_slug and uses enum `ADD VALUE IF NOT EXISTS`. Production was verified at this head on 2026-11-04 before the GCP release; the release did not run migrations.

### Individual asset tracking schema — migration c9e1a3b5d7f2 (2026-11-05)

- Every constraint sits on a new nullable/defaulted column or a new table, so the upgrade cannot fail on existing production
  rows. `inventory_items.tracking_mode` is added `NOT NULL DEFAULT 'bulk'` (constant default = metadata-only change).
- Rollback = previous image on the new schema works (it ignores the new columns). Two caveats if a regional store has been created
  first: the old `/store` and old item-create pick an arbitrary store (`LIMIT 1` without order), and the old region delete would hit
  the `stores.region_id` RESTRICT FK (500, no data loss).
- Optional pre-release check for the human (read-only): `SELECT org_id, count(*) FROM stores WHERE region_id IS NULL GROUP BY 1 HAVING count(*) > 1`
  (the API assumes at most one central store per org; the migration does not require it).
- Verified on the Docker DB: upgrade, `downgrade -1`, upgrade; `alembic heads` = one head; models match the migrated schema
  (compare_metadata shows no Phase 1 differences).

### Individual asset tracking Phase 2 schema — migration d5b8e1f3a7c4 (2026-11-06)

- Four nullable columns and one index; no data change, no constraint on existing rows, so the upgrade cannot fail on production
  data. Rollback = the previous image on the new schema works (it ignores the new columns).
- No new status or CHECK: `ck_asset_units_status` already allowed every status Phase 2 uses.
- Units are **not** mirrored into `inventory_issuances`/`inventory_transactions`; the unit event log is their history. Since Phase 3 the
  reports, the dashboard counter, the issuances summary and the store totals read `asset_units` directly (KI-52 closed). Phase 3 added no
  migration: its queries use the existing `ix_asset_units_holder`, `ix_asset_units_status`, `ix_asset_units_item_status`, `ix_asset_units_org_id`
  and `ix_asset_units_store_id` indexes.
- Verified on the Docker DB: upgrade, `downgrade -1`, upgrade; `alembic heads` = one head.

### Guard leave schema — migration e6c9f2a4b8d1 (2026-12-16)

Additive migration after d5b8e1f3a7c4; models in backend/models/leave.py, registered in db/base.py.
All three tables inherit UUID id/org_id, created_at/updated_at and created_by. Every org_id and filtered
foreign key is indexed. Strings are used for status and pay_rule; existing employment enums are unchanged.

- leave_types: name (unique per org), nullable days_allowed/cycle_months/full_pay_days; pay_rule
  full|half|unpaid|tiered (default full); requires_document (default false); active (default true).
  Entitlement/pay fields are configuration only. Seeded per organization by migration and startup,
  using ON CONFLICT DO NOTHING so HR changes are preserved.
- leave_requests: employee_id and leave_type_id (RESTRICT); start_date, end_date, days, reason;
  nullable document_url (existing employee-document object path); status pending|approved|rejected|
  cancelled|completed (default pending); requested_by/decided_by (users, SET NULL), decided_at,
  decision_note, actual_return_date. days initially includes both endpoints; early return reduces days
  while original requested dates remain. Composite index (org_id, employee_id, start_date, end_date).
- leave_relievers: leave_request_id (CASCADE), reliever_employee_id and site_id (RESTRICT), start_date,
  end_date. Composite index (org_id, reliever_employee_id, start_date, end_date). Effective cover is derived
  from parent status and actual_return_date; no scheduler or permanent allocation mutation.

CHECK constraints validate date order, nonnegative days, configured cycle > 0, nonnegative allowance/
full-pay days, and status/pay-rule choices. Tenant ownership and overlap rules are enforced in the API.
No payroll schema or entitlement ledger is added. No historical employment statuses are rewritten.

Rollout: apply migration before backend deployment. Verify upgrade/downgrade/upgrade on the disposable local
PostgreSQL database. Production migration remains a release action. Rollback uses the previous backend with
these additive tables retained (old code does not enforce leave); downgrade drops leave data and is for test
verification only, not a production rollback strategy.

### Bulk SMS schema — migration e7a2c4f6b8d0 (2026-12-16)

- Two new tables only (`sms_campaigns`, `sms_messages`); no existing table, enum or row is touched, so the previous image works on
  this schema (rollback = old image). Statuses are plain strings, no native enums.
- Queue semantics live in `attempted_at`: claimed rows are committed before the provider call and never re-sent; claimed rows still
  `pending` after 10 minutes become `failed` (outcome unknown). See BUSINESS_RULES.md "Bulk SMS".
- Downgrade drops both tables (test verification only, not a production rollback strategy).
- Verified on the Docker DB: full chain from scratch, upgrade, `downgrade -1`, upgrade; `alembic heads` = one head (`e7a2c4f6b8d0`).


### SMS settings — migration e8b3d5f7a9c1 (2026-12-17)

- Adds nullable `organizations.sms_settings` JSON. Null preserves environment configuration; saved settings override it per organization.
- Stores enable/test-mode flags, sender ID, and encrypted API/secret keys. Settings responses never return keys. See `docs/SMS_SETTINGS.md` for encryption-key requirements.
- Production upgrade from `e7a2c4f6b8d0` verified at head, after a readable private backup at `gs://elitagroup-securitypro-backups/releases/20261217-5a63808/pre-release.dump`.

Production verification (2026-12-31): migration `f3a6c8e1b5d9` applied after a verified private backup and a zero-conflict active-allocation preflight. Database confirmed at head; see `docs/DEPLOYMENT.md` for release details.
