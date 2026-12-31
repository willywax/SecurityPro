---
last_updated: 2026-12-31
status: curated; invariants taken from docs/BUSINESS_RULES.md and code, not DB constraints unless stated
---

# Data model: invariants and migration rules

Per-table columns, enum storage and the migration list are in [DATABASE.md](DATABASE.md). This file is what must stay true.

## Key entities
`organizations` (tenant) → `users` (+ `user_zone_assignments`) · `zones` → `regions` → `sites` / `employees` ·
`clients` → `sites` · `employees` → `employee_contracts`, `employment_periods`, `employee_site_allocations`,
`inventory_issuances`, `payrolls`, bank/referee/NOK/documents · `stores` (optionally `regions`) → `inventory_items` → `inventory_transactions` / `asset_units` → `asset_unit_events` (+ `asset_unit_counters`) ·
`invoices` → `invoice_sites`/`invoice_items` · `daily_logs` → attendance/incidents · `users` → `user_site_assignments`. Alembic head: `d5b8e1f3a7c4`.

## Invariants (enforced in code unless noted; almost none by DB constraint, so bugs corrupt silently)
1. **Tenancy**: every row has `org_id`; every query filters it. No FK, no RLS.
2. **One active contract per employee** (router logic only; legacy `/employees/{id}/contracts` can break it, KI-05).
3. **One active allocation per guard** (partial unique index since `f3a6c8e1b5d9`); `employees.availability_status` and `current_site_id`
   mirror the row dated **today**, not a scheduled one (`leave_service.sync_current_sites`). Allocate, transfer,
   deallocate, site deactivation approval and offboarding must all keep them in sync.
4. **Employee status vs contract**: contract expiry → employee `inactive`; terminate → `terminated`; create/renew → `active`;
   offboarding maps departure reason → status; rehire → `rehired`. Only `active`/`rehired` count as current.
5. **Stock arithmetic**: `available = current_count − issued_count`; issue ≤ available; return ≤ outstanding; every movement
   writes an `inventory_transactions` row. "Still out" = `quantity_returned < quantity_issued` (not `return_status`).
6. **Guard kit** is an org-wide list of items; completion/kit scores derive from held issuances.
7. **Geography**: zone derived via `region_id → regions.zone_id`; NULL `region_id` = outside every zone.
8. **Files**: store GCS object paths, never URLs.
9. **IDs** (`EMP0001`, `CON0001`, …) are max+1 strings, not unique-constrained (KI-03/KI-04). `employees.employee_type` is
   `guard|staff` (required, default guard).
10. **Money** is `Float` TZS; invoice dates are strings (KI-35, debt). (`asset_units.unit_cost` is `Numeric(14,2)`.)
11. **Individual asset units** (`inventory_items.tracking_mode = 'individual'`): enforced by DB where noted.
    - One *live* unit per `unit_code` per org (partial unique index, `status <> 'written_off'`); `(unit_code, generation)` unique;
      a unit is replaced at most once. A written-off code is reused only by a replacement (same code, `generation + 1`,
      `replaces_unit_id` set, old unit must be `written_off` and the newest generation). **History keys on `asset_units.id`, never `unit_code`.**
    - Serials come only from `asset_unit_counters` via one atomic upsert (never max+1); replacements do not consume serials.
    - `regions.region_code` / `inventory_items.short_code` are unique per org (partial unique indexes) and immutable once any unit
      uses them (API rule); a code used as a series is never reassigned.
    - Individual items keep the *stored* `current_count/issued_count/written_off_count` at 0 and every count flow returns 409 for them; since Phase 2 the
      numbers shown are **derived from unit statuses** (`utils.asset_units.derive_item_numbers`): `registered_count = sum(unit_counts)`,
      `current_count = in_store + issued + damaged`, lost/absconded are separate and in neither `current_count` nor `written_off_count`;
      `tracking_mode` may become `individual` only with zero stock, no issuance history and a short code; back to `bulk` only with no units.
    - Units are never deleted (RESTRICT FKs); a store that holds units cannot change region.
    - Holder: `issued` units have `holder_type/holder_id`; `absconded` keeps them for the record; every other status has none. Only `issued`
      units are "held": lost and absconded units never count toward the guard kit or profile completion.
    - Every status change writes an `asset_unit_events` row (holder snapshot, store, `event_date`, exact `condition`, `cross_region` on issue).
      Issue locks rows `FOR UPDATE ORDER BY id`: of two concurrent issues of one unit exactly one wins.
12. **Stores**: at most one store per region (DB) and at most one central store with no region (API only). Store zone = `regions.zone_id`;
    a regionless store is outside every zone, so zone managers never see it.
13. **SMS** (`sms_campaigns`, `sms_messages`): a message row with `attempted_at` set is never sent again (claim committed before the
    provider call, `FOR UPDATE SKIP LOCKED`); `phone` is always normalised `255XXXXXXXXX` and resolved server-side; a campaign leaves
    `queued` for `cancelled` only while no message is attempted; final statuses (`sent`/`partial`/`failed`/`cancelled`) never change.
    Zone managers' campaigns contain only employees of their zones. See BUSINESS_RULES.md "Bulk SMS".

## Migration rules (production = Neon, migrated by the human at release; deploy scripts do NOT run migrations)
- Never edit a committed migration (hook-enforced). Single linear chain; `alembic heads` must show one head.
- **Backward compatible (expand/contract)**: rollback is an older Cloud Run revision running against the already migrated DB.
  Additive changes only per release; drop/rename in a later release after the code stopped using the column.
- Enum additions: `ADD VALUE IF NOT EXISTS` in an autocommit block, for the type the column really stores.
- Hand-write migrations; autogenerate would propose dropping `notifications` and `uq_guard_kit_items_org_item`.
- Verified 2026-11-03: the full chain applies to an empty Postgres 16 (Docker) and `downgrade -1` + `upgrade head` works for the
  latest migration. Older downgrades are Unverified.
- Procedure: `/db-change`. Production steps: [DEPLOYMENT.md](DEPLOYMENT.md).

## Site access (2026-11-03)
`users` → `user_site_assignments` → `sites` → `events`. Site manager scope is independent of geography and requires active assignments. Current staff scope is determined by `employees.current_site_id` and active/rehired status. Replacement assignments preserve inactive history and serialize on the target user. (Head at that time: `b8d2f0a4c6e1`; current head `d5b8e1f3a7c4`.)

