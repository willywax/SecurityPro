# 0002 Multi-tenancy by `org_id` column
Status: accepted (evident from `backend/models/base.py`)

**Context.** One deployment serves several security companies.

**Decision.** Every table inherits `org_id` from `BaseModel`; every query must filter by the `org_id` JWT claim. No FK to
`organizations`, no row-level security.

**Consequences.** Simple, but isolation depends on developer discipline: PK lookups without `org_id` exist (KI-28) and
nothing in the DB catches a leak. Reviews must check `org_id` on every query (`.claude/agents/code-reviewer.md`).
Candidate hardening: FK + composite indexes, or RLS (not started).
