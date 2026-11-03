# 0006 Prefer string status columns over native enums
Status: accepted for new code (stated in `docs/AGENT_QUICKSTART.md`); older columns mixed

**Context.** Native PostgreSQL enums store UPPERCASE member names unless `values_callable` is used, and adding values needs
`ALTER TYPE ... ADD VALUE` outside a transaction (several migrations exist for this, e.g. `f2a3b4c5d6e7`, `g3b4c5d6e7f8`).

**Decision.** New status fields are `String` columns with the allowed values documented in a comment; existing native enums stay.

**Consequences.** Enum storage is inconsistent across tables (KNOWN_ISSUES "Inconsistencies"). Raw SQL against enum columns must
use the stored case. See `docs/DATABASE.md` enum gotcha.
