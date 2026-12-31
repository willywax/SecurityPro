---
last_updated: 2026-12-31
status: curated from code and docs/BUSINESS_RULES.md; no Swahili terms exist in the code (UI is English)
---

# Domain: glossary and core rules

Full module-by-module rules: [BUSINESS_RULES.md](BUSINESS_RULES.md). Role matrix: [API.md](API.md#role-permissions-matrix).

## Glossary
| Term | Meaning in this code |
|---|---|
| Organization / org | Tenant (a security company). `org_id` on every row. |
| Guard / Staff | `employees.employee_type`: `guard` (deployable to sites) or `staff` (office). Staff are excluded from allocatable lists and `unallocated_guards`. |
| Zone → Region → Site | Geography hierarchy. A zone manager sees only assigned zones. |
| Zone manager (two meanings) | The **user role** `zone_manager` (access via `user_zone_assignments`) vs an **employee** with job title "Zone Manager" (`zone_managers`, display only). |
| Client / Site | Customer account / a guarded location belonging to a client. Site status: active, inactive, under_review. |
| Allocation / Transfer | A guard placed at a site (dated) / moved between sites (audit row `guard_transfers`). |
| Contract | Fixed term, **3 or 6 months**, one active per employee; extension 1–24 months; renew from non-active. |
| Employment period | One stint of employment (turnover tracking); rehire starts a new period. |
| Offboarding / Rehire | Departure with reason (resigned, terminated, contract_expired, absconded, other) / return of a former employee. |
| Former employee | resigned, terminated, absconded, inactive. Hidden from lists/selectors; visible to admin/director/hr only. |
| Absconded | Guard left without returning assets; outstanding assets are written off automatically. |
| Store / Item / Asset type | One central store per org; stock items; item categories. |
| Issuance / Return / Write-off | Assets given out (to employee or site) / returned / removed from stock (damaged, lost, expired, obsolete, absconded). |
| Guard kit | Org-wide standard item list each guard should hold (required vs optional); drives kit score and profile completion. |
| Profile completion | 8 sections × 12.5 % (basic, photo, bank, referee, NOK, contract, assets, documents). |
| Daily log | One two-shift (morning/evening) attendance + incident record per site per day. |
| NIN | Tanzanian national ID, exactly 20 digits. Phones: `^(\+255|0)[67]\d{8}$`. |
| TZS | Currency; money stored as float, no VAT/tax model. |

## Rules that must not regress (details and exceptions in BUSINESS_RULES.md)
- Roles: `admin`/`director`/`hr` full access; `zone_manager` zone-scoped; user management admin/director only;
  site deactivation approval admin/director (+ legacy manager); contract extension admin/hr/zone_manager.
- Contract create expires the previous active one; terminate needs a reason ≥ 20 chars; patch only salary/notes on active.
- Allocation: not to inactive or pending-deactivation sites; one active allocation per guard; `end_date` is the last day (inclusive) and
  the next allocation may start on it; transfer ends the old site the day before; future changes apply on their date; zone manager needs the site's zone (both zones for transfer).
- Only active/rehired employees can be issued assets or offboarded.
- Payroll prefills salary from the active contract. Invoice/payroll status changes are UI-enforced only (KI-35).
- Gaps people assume are rules: region matching on allocation, approvals for contract extension/payroll, scheduled
  expiry. **None are implemented.**

## Unverified
- Real-world meaning of statuses beyond the code (e.g. `under_review` sites, `prospect` clients) and the business's own payroll
  calendar. Priorities and "must never break" areas beyond employee data/assets/contracts/zones are owner-defined (see ROADMAP).
