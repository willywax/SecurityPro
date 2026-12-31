---
last_updated: 2026-12-31
status: PROVISIONAL. Derived from the code analysis; the owner has not yet given priorities. Sizes: S (hours), M (days), L (week+).
---

# Roadmap

Rule for every item: employee, contract, asset, allocation, zone, payroll and invoice data must not break (see CLAUDE.md DoD).
When the owner sets priorities, reorder this file; `/next-improvement` follows it top-down.

## P0: protect production and data
| # | Item | Size | Refs |
|---|---|---|---|
| 1 | Make deploys safe: add migration step to the release process, stop `--set-env-vars` wiping env, set `CORS_ORIGINS`; delete dead workflow | S | KI-39, KI-40, `deploy.sh`, `.github/workflows/deploy.yml` |
| 2 | Close open endpoints: `/employees/{id}/photo/view` auth, remove `/regions/test`, fail-fast on missing `JWT_SECRET_KEY`, gate seed admin | S | KI-22–25 |
| 3 | Role checks on all write endpoints via a shared `require_roles` dependency; zone scoping on detail endpoints | M | KI-20, KI-21, `routers/*` |
| 4 | Test safety net: fixture data seeder for the Docker DB so the integration suite runs, add `httpx`, run it in CI | M | KI-43, `backend/tests/` |

## P1: correctness of core data
| # | Item | Size | Refs |
|---|---|---|---|
| 5 | Bulk payroll duplicate `payroll_id` (flush) | S | KI-03 |
| 6 | ~~Exclude former employees from allocation lists and allocate~~ Done 2026-12-31 | S | KI-08 |
| 7 | Unique-safe ID generation (DB sequences or unique constraints + retry) | M | KI-04 |
| 8 | Create employment period on employee create | S | KI-10 |
| 9 | Retire legacy contract endpoints that bypass the lifecycle | S | KI-05 |
| 10 | Issuance `return_status` sync / single "outstanding" definition | M | KI-06, KI-07, KI-18 |
| 11 | Soft-delete/status instead of hard delete for employees, sites, clients | M | KI-11 |
| 12 | Scheduled contract expiry (Cloud Scheduler) instead of startup-only | M | KI-36 |

## P2: quality and scale
| # | Item | Size | Refs |
|---|---|---|---|
| 13 | Money to `Numeric`, invoice dates to `date`, payroll/invoice status transitions enforced | M | KI-35 |
| 14 | N+1 and unpaginated endpoints; missing indexes | M | Performance section of KNOWN_ISSUES |
| 15 | Token refresh flow, case-insensitive login, password policy/rate limit | M | KI-12, KI-13, KI-29 |
| 16 | Frontend lint + tests + error boundary; code-splitting (1 MB bundle) | M | KNOWN_ISSUES Testing |
| 17 | Remove dead code (`assets.py`, CRA leftovers, Mongo-era files, stale `backend/*.md`) | S | KNOWN_ISSUES Dead code |
| 18 | Payments UI, approval workflows, events module | L | KI-30, KI-31, KI-34 |

## Individual asset tracking (owner-requested, 4 phases)
| Phase | Item | Status |
|---|---|---|
| 1 | Region codes, per-region stores, unit registration/replacement/write-off, count-flow 409 for individual items | **Implemented locally 2026-11-05/06** (backend + frontend; migration `c9e1a3b5d7f2` not on Neon; UI not click-tested in a browser) |
| 2 | Issue/return/lose/abscond/recover units to employees and sites; derived item counts; offboard, bulk-return and guard-kit handling for individual items (KI-50) | **Implemented locally 2026-11-06** (Stage A backend + tests, Stage B frontend; `npm run build` passes; UI not click-tested, KI-56; migration `d5b8e1f3a7c4` not on Neon) |
| 3 | Text labels for manual code entry, unit history page + search by code, code-level reconciliation report, totals that include units (KI-49, KI-52) | **Stages A and B implemented locally 2026-11-06**, no Phase 3 migration. Text labels/calibration, code lookup/history, reconciliation and explicit totals implemented; build and automated checks pass. Not click-tested; real A4 print not verified (KI-61, KI-62) |
| 4 | Existing-stock migration / scanning proposal | **Not planned.** Scanning is cancelled; unit codes are typed by hand. Do not build scanning or a “Verify kit” scan workflow. |
