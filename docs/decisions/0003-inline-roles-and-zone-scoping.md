# 0003 Inline role checks; zone scoping via helper
Status: accepted, known weak (KI-20, KI-21)

**Context.** Roles: `admin`, `director`, `hr` (full access) and `zone_manager` (scoped to assigned zones). The `roles` table
(custom permissions) exists but is unused (KI-37).

**Decision.** Role checks are written inline in handlers as sets (`{"admin","director","hr"}`). Zone scoping is the helper
`get_zone_ids_for_user` in `backend/middleware/zone_scope.py` (`None` = full access), applied to list endpoints.

**Consequences.** Fast to write, inconsistent in practice: many writes have no check and detail endpoints are not zone-scoped.
Role sets are duplicated in the frontend (`constants/userRoles.js`). Direction: shared `require_roles` dependency (ROADMAP #3).
