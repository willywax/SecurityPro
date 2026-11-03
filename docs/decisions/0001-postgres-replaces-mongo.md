# 0001 PostgreSQL replaces MongoDB
Status: accepted (evident from code; date Unverified, before 2026-03-25)

**Context.** The project was bootstrapped on emergent.sh with a FastAPI/React/Mongo template (`.emergent/emergent.yml`).
Data is relational (employees, contracts, allocations, inventory, payroll, invoices).

**Decision.** Move to PostgreSQL (Neon) with async SQLAlchemy and Alembic migrations.

**Consequences.** Real migrations and FKs, but remnants remain: Mongo-era Pydantic classes in `backend/models/__init__.py`,
stale `README.md`, `backend/MIGRATION_*.md`. Rollback story depends on migration discipline (see 0007 and `docs/DATA_MODEL.md`).
