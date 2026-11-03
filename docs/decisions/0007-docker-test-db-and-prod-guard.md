# 0007 Disposable Docker DB for dev/tests; production guarded by a hook
Status: accepted 2026-11-03 (owner decision)

**Context.** `backend/.env` points at the production Neon database, and `db/session.py` / `alembic/env.py` load it implicitly.
The root `docker-compose.yml` also loads it.

**Decision.** Develop and test only against `docker-compose.test.yml` (Postgres 16, port 5433, tmpfs). Commands that can reach a
database must set `DATABASE_URL` to localhost inline; `.claude/hooks/guard.py` blocks them otherwise. Production migrations run
only at release, by the human.

**Consequences.** Safe local iteration; the full Alembic chain is proven to build from scratch. Integration tests still need a
fixture data seeder (KI-43, ROADMAP #4).
