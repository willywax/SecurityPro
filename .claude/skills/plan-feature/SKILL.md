---
name: plan-feature
description: Plan a SecurityPro feature or change before coding. Clarifies requirements, explores affected code, writes a plan, and waits for approval.
argument-hint: "<feature or change>"
---
# Plan a feature: $ARGUMENTS

1. **Clarify.** Restate the goal. Ask the user only about decisions you cannot settle from code/docs (roles, who sees what,
   money/status rules). Role names in requests are often wrong: map to `admin/director/hr/zone_manager` (CLAUDE.md).
2. **Explore (read-only).** Read `docs/AGENT_QUICKSTART.md`, then the relevant `docs/DATABASE.md`, `API.md`,
   `BUSINESS_RULES.md`/`DOMAIN.md`, `FRONTEND.md` sections, the router/model/service/page files, and `docs/KNOWN_ISSUES.md`
   (the thing you plan to touch may be a known quirk). Do not read `.env`.
3. **Blast radius.** List what could break: employee data (contracts, allocations, assets, payroll, periods), zone scoping,
   enum storage, React Query keys, role matrix, existing migrations. Say how each will be protected/tested.
4. **Write the plan** (short): files to change, migration needed? (backward compatible, see `.claude/rules/backend-db.md`),
   role/zone rules, tests to add (offline where possible), docs to update, rollout/rollback note, size S/M/L.
5. **Stop and wait for approval.** Do not edit code before the user approves the plan.
