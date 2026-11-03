---
paths:
  - "backend/models/**"
  - "backend/alembic/**"
  - "backend/db/**"
  - "backend/seed.py"
---
# Database and migration rules

- Production is Neon, reached through `backend/.env`. Migrations reach production only when the human runs them at
  release. Claude runs them only against the Docker test DB (`DATABASE_URL` localhost:5433).
- Never edit a committed migration (hook-enforced). One new file per change, `down_revision` = the current single head.
- **Backward compatible only (expand/contract).** Rollback = redeploy the previous Cloud Run revision against the already
  migrated DB, so the old code must still work: add nullable/defaulted columns, add tables/indexes; do NOT drop or rename
  in the same release as the code that stops using them; no NOT NULL without a server default or backfill.
- Backfills run inside the migration and must be idempotent and safe on large tables.
- New enum values: `ALTER TYPE ... ADD VALUE IF NOT EXISTS` inside `op.get_context().autocommit_block()`, for the case
  the column actually stores (see `docs/DATABASE.md` enum gotcha).
- Prefer `String` status columns; native enums need `values_callable` for lowercase storage.
- New model: import it in `backend/db/base.py`; give every table `org_id` + `ix_<table>_org_id`, index every filtered FK,
  explicit `ondelete`.
- `alembic revision --autogenerate` is unsafe here (would drop `notifications` and `uq_guard_kit_items_org_item`): hand-edit.
- Verify on the Docker DB: `upgrade head`, `downgrade -1`, `upgrade head`, `alembic heads` = one head. Then update
  `docs/DATABASE.md` (schema + migration table) and `docs/DATA_MODEL.md` if an invariant changed.
- `seed.py` runs on every server start and creates a default admin if the demo org is missing (KI-25): never run it
  against production.
