---
name: db-change
description: Safe database schema change - model edit, hand-written backward-compatible Alembic migration, verified on the Docker test DB including downgrade.
argument-hint: "<schema change>"
disable-model-invocation: true
---
# DB change: $ARGUMENTS

Production (Neon) is reached through `backend/.env`. Claude never runs migrations there; the human does at release.

1. Read `.claude/rules/backend-db.md`, `docs/DATA_MODEL.md`, and the affected tables in `docs/DATABASE.md`.
2. **Design backward compatible** (expand/contract): rollback is the old image on the new schema. Additive only; backfill in
   the migration; no drops/renames/NOT NULL-without-default in the same release as the code change.
3. Edit the model (+ import in `backend/db/base.py` if new). Write ONE new migration by hand
   (`down_revision` = output of `alembic heads`). Do not use autogenerate output as-is.
4. Verify on a fresh Docker DB:
   `docker compose -f docker-compose.test.yml up -d --wait`, `export DATABASE_URL=...localhost:5433...`, then from `backend/`:
   `alembic upgrade head` -> `alembic downgrade -1` -> `alembic upgrade head` -> `alembic heads` (one head).
5. **Data check**: with data present (insert representative rows before upgrading, or run the app flows), confirm existing
   rows survive and constraints/backfills behave. Use the previous app code path as the "old code" sanity check.
6. Run the offline tests; add a test for new rules.
7. Update `docs/DATABASE.md` (table + migration list), `docs/DATA_MODEL.md` (invariants), `docs/API.md` if responses change.
8. Hand the user the production steps: backup/restore point in Neon (Unverified), the exact `alembic upgrade head` command for
   THEM to run, the expected new head id, and the rollback plan (previous Cloud Run revision; no downgrade in production).
