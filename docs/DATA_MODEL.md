---
last_updated: 2026-11-03
status: curated; invariants taken from docs/BUSINESS_RULES.md and code, not DB constraints unless stated
---

# Data model: invariants and migration rules

Per-table columns, enum storage and the migration list are in [DATABASE.md](DATABASE.md). This file is what must stay true.

## Key entities
`organizations` (tenant) → `users` (+ `user_zone_assignments`) · `zones` → `regions` → `sites` / `employees` ·
`clients` → `sites` · `employees` → `employee_contracts`, `employment_periods`, `employee_site_allocations`,
`inventory_issuances`, `payrolls`, bank/referee/NOK/documents · `stores` → `inventory_items` → `inventory_transactions` ·
`invoices` → `invoice_sites`/`invoice_items` · `daily_logs` → attendance/incidents · `users` → `user_site_assignments`. Alembic head: `b8d2f0a4c6e1`.

## Invariants (enforced in code unless noted; almost none by DB constraint, so bugs corrupt silently)
1. **Tenancy**: every row has `org_id`; every query filters it. No FK, no RLS.
2. **One active contract per employee** (router logic only; legacy `/employees/{id}/contracts` can break it, KI-05).
3. **One active allocation per guard**; `employees.availability_status` and `current_site_id` mirror it. Allocate, transfer,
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
10. **Money** is `Float` TZS; invoice dates are strings (KI-35, debt).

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
`users` → `user_site_assignments` → `sites` → `events`. Site manager scope is independent of geography and requires active assignments. Current staff scope is determined by `employees.current_site_id` and active/rehired status. Replacement assignments preserve inactive history and serialize on the target user. New Alembic head: `b8d2f0a4c6e1`.

