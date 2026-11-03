---
name: fix-bug
description: Fix a bug the SecurityPro way - reproduce, write a failing test, fix the cause, verify, update KNOWN_ISSUES.
argument-hint: "<bug description or KI-xx id>"
---
# Fix bug: $ARGUMENTS

1. **Find it in `docs/KNOWN_ISSUES.md`** (KI-xx) and read the related business rule. Other code may depend on the quirk.
2. **Start the test DB**: `docker compose -f docker-compose.test.yml up -d --wait` and
   `export DATABASE_URL="postgresql+asyncpg://test:test@localhost:5433/securitypro_test"`. Never use `backend/.env`.
3. **Reproduce** with a failing test, offline if possible (see `.claude/rules/tests.md`). Show the failure output.
4. **Fix the cause**, minimal diff. No drive-by fixes: log other bugs in KNOWN_ISSUES.md instead.
5. **Verify**: the new test passes; the 3 offline test files pass; `npm run build` if frontend changed; manually re-check the
   neighbouring flows (employee/contract/allocation/inventory/payroll) that share the code path.
6. **Docs**: mark the KI item resolved (keep the id), correct any doc that described the old behaviour, bump `last_updated`.
7. Report: root cause, test added, what you re-verified, what remains unverified.
