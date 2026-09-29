---
last_updated: 2026-09-29
generated_by: codebase analysis
status: auto-generated — keep in sync when making changes
---

# SecurityPro Documentation Index

Reference docs for SecurityPro ("Opsys" / Lakezone Operation System), a multi-tenant FastAPI + React
platform for security-guard companies. These docs describe the code as it is, not as it should be.
Where code and docs disagree, the code wins — fix the doc.

## Quick Reference
| I want to... | Read this |
|---|---|
| Understand the project | [CODEBASE.md](CODEBASE.md) |
| Add/change a DB model | [DATABASE.md](DATABASE.md) |
| Add/change an endpoint | [API.md](API.md) |
| Add/change a frontend page | [FRONTEND.md](FRONTEND.md) |
| Understand a business rule | [BUSINESS_RULES.md](BUSINESS_RULES.md) |
| Start making changes | [AGENT_QUICKSTART.md](AGENT_QUICKSTART.md) |
| Check known issues | [KNOWN_ISSUES.md](KNOWN_ISSUES.md) |

## Last Updated
2026-09-29 — generated from branch `changes` at commit `15c8d3f` ("Persist list-page filters in the URL
via a shared useFilterState hook"). Alembic head: `fd2e9b24cce8`.

## Codebase Stats
| Metric | Count | Notes |
|---|---|---|
| Total backend files | 104 Python files | git-tracked under `backend/` (23 routers, 17 model modules, 19 migrations, 6 test files, misc scripts); ~13.3k lines in app code |
| Total frontend files | 136 files in `frontend/src` | 89 excluding the 47 shadcn `components/ui` files; 38 pages, 22 service modules, 4 hooks; ~19.3k lines excluding `ui/` |
| Total DB tables | 38 | + `alembic_version`; 2 more legacy models (`assets`, `asset_issuances`) whose tables were dropped |
| Total API endpoints | 151 | registered (148 in 22 routers + 3 in `server.py`); 8 more in the unregistered `routers/assets.py` |
| Total frontend pages | 38 page components | 36 routed (+ `/settings` placeholder), `ZoneManagerDashboard` rendered inside `/dashboard`, `AssetList`/`AssetDetail` unrouted |
| Alembic migrations | 19 | linear chain |
| Known issues logged | 38 (KI-01 … KI-38) | plus tech-debt and performance sections |

## Related files outside `docs/`
- `DEPLOYMENT_GUIDE.md` — Cloud Run deployment (scripts: `deploy.ps1`, `deploy.sh`, `quick-update.ps1`).
- `memory/PRD.md` — original product requirements (partially outdated).
- `README.md` (repo root) — **outdated** (still describes the MongoDB setup).
- `design_guidelines.json` — UI design guidelines.
