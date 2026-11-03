---
paths:
  - "backend/routers/**"
  - "backend/middleware/**"
  - "backend/utils/**"
  - "backend/server.py"
---
# Backend API rules

- Every query filters `Model.org_id == org_id` (from `token_data["org_id"]`), including lookups by primary key.
- List/read endpoints a `zone_manager` can reach must use `get_zone_ids_for_user` (`None` = full access, `[]` = nothing).
  Detail endpoints are currently NOT scoped (KI-21): do not copy that into new code.
- Write endpoints need an explicit inline role check (most existing ones have none, KI-20). Use the real roles:
  broad tier `{admin, director, hr}`, top tier `{admin, director}`.
- No trailing slash on collection routes; static paths before `/{id}`; register new routers in `server.py`.
- Async only: `select()` + `await db.execute()`; `selectinload` for relationships; `flush()` before reading new rows.
- Business-rule violations: HTTP 400 with a user-facing message; 403 for role/zone; 404 via fetch-or-404 with `org_id`.
- Batch related lookups with `IN (...)`; no per-row queries or per-row URL signing in lists.
- Do not change a status/availability field without keeping its twin in sync: `employees.availability_status` and
  `current_site_id` follow the active allocation; employee status follows contract/offboarding (see `docs/DOMAIN.md`).
- Changing a response shape or endpoint: update `docs/API.md` and the matching `frontend/src/services/*Service.js`.
- Test with the Docker DB only (`DATABASE_URL` localhost). Never run the server or scripts against `backend/.env`.
