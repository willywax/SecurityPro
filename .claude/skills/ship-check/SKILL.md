---
name: ship-check
description: Run every available SecurityPro check, review the diff, confirm docs are current, and report PASS or FAIL.
---
# Ship check

Run from the repo root. Never touch the production DB (the hook enforces `DATABASE_URL` on localhost).

1. `docker compose -f docker-compose.test.yml up -d --wait` and
   `export DATABASE_URL="postgresql+asyncpg://test:test@localhost:5433/securitypro_test"`.
2. From `backend/`: `venv/Scripts/alembic.exe upgrade head` (fresh DB) and `venv/Scripts/alembic.exe heads` (exactly one head).
   If models changed: `downgrade -1` then `upgrade head` again.
3. `venv/Scripts/python.exe -m pytest tests/test_daily_logs_two_shift.py tests/test_daily_logs_list.py tests/test_issuance_filters.py -q`
   plus any test files added or changed in this diff.
4. If `frontend/` changed: `cd frontend && npm run build`.
5. **Diff review** (`git diff emergent...HEAD` and uncommitted) against CLAUDE.md, `.claude/rules/`, `docs/DOMAIN.md`:
   `org_id` on every query, zone scoping, role checks on writes, no secrets/real data, no edited old migrations, no trailing
   slashes, React Query invalidation, no unrelated changes. Consider delegating to the `code-reviewer` agent.
6. **Regression**: for each data area touched (employee, contract, allocation, inventory/issuance, payroll, invoice, zone
   scoping) state what was exercised and how.
7. **Docs current?** For every changed router/model/page/command: the matching `docs/*.md` (+ `last_updated`), KNOWN_ISSUES,
   ROADMAP, CLAUDE.md. List any that are stale.
8. `docker compose -f docker-compose.test.yml down`.

Report a table of checks (PASS / FAIL / NOT RUN with reason) and a final verdict. Any FAIL or stale doc = FAIL.
