---
last_updated: 2026-12-16
generated_by: codebase analysis
status: auto-generated — keep in sync when making changes
---

# Agent Quickstart Guide
(Read this first before making any changes)

## Before Making Any Change

1. Read [CODEBASE.md](CODEBASE.md) for architecture, env vars and versions.
2. Read [DATABASE.md](DATABASE.md) for the affected tables (columns, enum storage, indexes).
3. Read [API.md](API.md) for the affected endpoints and the role matrix.
4. Read [BUSINESS_RULES.md](BUSINESS_RULES.md) for constraints and status flows.
5. Check [KNOWN_ISSUES.md](KNOWN_ISSUES.md) — the thing you are about to "fix" may be a known quirk
   that other code depends on.
6. Read the specific router (`backend/routers/<module>.py`), model (`backend/models/<module>.py`),
   service (`frontend/src/services/<module>Service.js`) and page(s) (`frontend/src/pages/*.js`).
7. Role names in tickets often don't match the code. Real roles: `admin`, `director`, `hr`,
   `zone_manager`. Established mapping used so far: "hr_admin / super_admin / md / general_manager" →
   `{admin, director, hr}`; "super_admin / md" (top tier) → `{admin, director}`. Confirm with the user
   when unsure.

Quick facts:
- Backend: FastAPI + SQLAlchemy **async** (`AsyncSession`, `await db.execute(select(...))`).
- Frontend: React 19 + Vite, `.js` files contain JSX, `@/` alias = `src/`.
- All API routes live under `/api`; collection routes have **no trailing slash** (`redirect_slashes=False`).
- Migrations: Alembic in `backend/alembic/versions/`, hand-written, current head `e7a2c4f6b8d0`.

## Key Patterns to Follow

### Adding a new endpoint

Pattern used across `backend/routers/*.py` (schemas are declared at the top of the router file):

```python
from fastapi import APIRouter, HTTPException, Depends, Query, status
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime
from uuid import UUID

from db.dependencies import get_db
from middleware.zone_scope import get_zone_ids_for_user   # if zone-scoped
from models.widget import Widget
from utils.auth import get_token_data

router = APIRouter(prefix="/widgets", tags=["Widgets"])

MANAGE_ROLES = {"admin", "director", "hr"}   # inline role sets are the convention


class WidgetCreate(BaseModel):
    name: str
    notes: Optional[str] = None


class WidgetResponse(BaseModel):
    id: UUID
    org_id: UUID
    name: str
    notes: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


@router.get("", response_model=List[WidgetResponse])          # "" not "/"
async def list_widgets(
    search: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    org_id = UUID(token_data["org_id"])
    user_id = UUID(token_data["sub"])
    role = token_data.get("role", "")

    query = select(Widget).where(Widget.org_id == org_id)      # ALWAYS filter org_id
    allowed = await get_zone_ids_for_user(user_id, role, org_id, db)
    if allowed is not None:                                     # None = full access
        query = query.where(Widget.zone_id.in_(allowed))
    if search:
        query = query.where(Widget.name.ilike(f"%{search}%"))
    result = await db.execute(query.order_by(Widget.created_at.desc()))
    return result.scalars().all()


@router.post("", response_model=WidgetResponse, status_code=status.HTTP_201_CREATED)
async def create_widget(
    payload: WidgetCreate,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    org_id = UUID(token_data["org_id"])
    user_id = UUID(token_data["sub"])
    if token_data.get("role", "") not in MANAGE_ROLES:
        raise HTTPException(status_code=403, detail="Not authorized to manage widgets")

    widget = Widget(org_id=org_id, created_by=user_id, **payload.model_dump())
    db.add(widget)
    await db.commit()
    await db.refresh(widget)
    return widget
```

Then register it in `backend/server.py`: add `from routers import widgets` with the other imports and
`api_router.include_router(widgets.router)` in the include block.

Conventions:
- Errors: `raise HTTPException(status_code=404, detail="Widget not found")`; 400 for business-rule
  violations, 403 for role/zone violations. Messages are user-facing (shown in toasts).
- Fetch-or-404 pattern: `select(Model).where(Model.id == id, Model.org_id == org_id)` +
  `scalar_one_or_none()`.
- Pagination (when needed): `page: int = Query(1, ge=1)`, `page_size: int = Query(50, ge=1, le=100)`,
  count with `select(func.count()).select_from(query.subquery())`, return
  `{<plural>: [...], total, page, page_size, total_pages}` so the frontend's `unwrapListResponse` works.
- Enrich related names with **batched** `IN` queries (see `sites.get_sites`, `employees.build_employee_responses`)
  — do not query per row.
- Partial updates: `for field, value in payload.model_dump(exclude_unset=True).items(): setattr(obj, field, value)`.
- Use `await db.flush()` when you need a new row's `id` (or need a later SELECT to see it) before commit
  — sessions have `autoflush=False`.
- Declare static paths (`/for-issuance`, `/payments`, `/check`) **before** `/{id}` routes in the file.
- Import models lazily inside functions only when needed to avoid circular imports (existing code does this).
- Pydantic v2 API: `model_dump()`, `model_validate()`, `field_validator`, `model_validator`.

### Adding a new model

```python
# backend/models/widget.py
"""Widget model."""
from sqlalchemy import Column, String, Text, ForeignKey
from sqlalchemy.orm import relationship
from sqlalchemy.dialects.postgresql import UUID
from models.base import BaseModel      # gives id, org_id, created_at, updated_at, created_by


class Widget(BaseModel):
    """What a widget is."""
    __tablename__ = "widgets"

    site_id = Column(UUID(as_uuid=True), ForeignKey("sites.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String, nullable=False)
    status = Column(String, nullable=False, default="active", server_default="active")  # active|inactive
    notes = Column(Text, nullable=True)
```

Then:
1. Import it in `backend/db/base.py` (Alembic's metadata source).
2. Write a migration in `backend/alembic/versions/` (hand-written style, `down_revision = "<current head>"`),
   creating the table with `id`, `org_id`, `created_at` (`server_default=sa.text("now()")`), `updated_at`,
   `created_by`, and indexes (`ix_<table>_org_id` at minimum, plus every FK you filter on). If you use
   `alembic revision --autogenerate`, review it carefully: `notifications` is not in `db/base.py` and
   `uq_guard_kit_items_org_item` is not on the model, so autogenerate will propose dropping them.
3. `cd backend && alembic upgrade head`.

Model conventions:
- UUID PKs and FKs: `UUID(as_uuid=True)`; always pick an explicit `ondelete` (CASCADE for owned children,
  SET NULL for references).
- Prefer `String` status columns with a comment listing allowed values (newer code) over native enums.
  If you do use `SQLEnum`, pass `values_callable=lambda e: [m.value for m in e]` so lowercase values are
  stored (see `availability_status`); otherwise PG stores UPPERCASE member names.
- Snapshot display names you need historically (`site_name`, `employee_name`, `issued_to_name`).
- Add `relationship(..., cascade="all, delete-orphan")` only for truly owned children; remember a
  relationship **without** a delete cascade makes the ORM NULL the child FK on parent delete.

### Adding a new frontend page

1. Create `frontend/src/pages/WidgetList.js` (JSX in `.js` is fine).
2. Register it in `frontend/src/App.js` inside the protected layout route:
   `<Route path="/widgets" element={<WidgetList />} />`.
3. Add a sidebar entry in `components/layout/Sidebar.js` (`topNavigation`, `bottomNavigation` or
   `assetsSubNav`) with `allAccess`/`zoneManager` flags.

List-page pattern (condensed from `ClientList.js`):

```jsx
import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { useFilterState } from '@/hooks/useFilterState';
import { Card, CardContent } from '../components/ui/card';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '../components/ui/table';
import { Loader2 } from 'lucide-react';
import widgetService from '@/services/widgetService';

const FILTER_DEFAULTS = { search: '', status: 'all', page: '1' };   // strings only

const WidgetList = () => {
  const navigate = useNavigate();
  const { filters, setFilters, setFilter, clearFilters, hasActiveFilters } = useFilterState(FILTER_DEFAULTS);
  const page = Number(filters.page);
  const [debouncedSearch, setDebouncedSearch] = useState(filters.search);
  useEffect(() => {
    const t = window.setTimeout(() => setDebouncedSearch(filters.search), 300);
    return () => window.clearTimeout(t);
  }, [filters.search]);

  const { data, isLoading, isError, error } = useQuery({
    queryKey: ['widgets', { page, search: debouncedSearch, status: filters.status }],
    queryFn: () => widgetService.getAll({
      page, page_size: 25,
      search: debouncedSearch || undefined,
      status_filter: filters.status !== 'all' ? filters.status : undefined,
    }),
  });
  const rows = data?.data || [];

  // when changing a filter, reset the page: setFilters({ status: v, page: '1' })
  // pagination: setFilter('page', String(page + 1))
  if (isLoading) return <div className="flex items-center justify-center py-12"><Loader2 className="w-8 h-8 animate-spin text-slate-400" /></div>;
  if (isError) return <Card><CardContent className="py-12 text-center text-red-600">{error?.response?.data?.detail || 'Failed to load widgets'}</CardContent></Card>;
  return (/* header, filters, <Table> rows with onClick={() => navigate(`/widgets/${row.id}`)} */ null);
};

export default WidgetList;
```

Mutation pattern (from `ClientDetail.js` / `SiteDetail.js`):

```jsx
const queryClient = useQueryClient();
const saveMutation = useMutation({
  mutationFn: (payload) => (isCreate ? widgetService.create(payload) : widgetService.update(id, payload)),
  onSuccess: (widget) => {
    queryClient.invalidateQueries({ queryKey: ['widgets'] });   // required: global staleTime is 5 min
    queryClient.setQueryData(['widget', widget.id], widget);
    toast.success(isCreate ? 'Widget created' : 'Widget updated');
    navigate(`/widgets/${widget.id}`);
  },
  onError: (error) => toast.error(formatApiError(error, 'Failed to save widget')),
});
```

Conventions: `toast` from `sonner`; `formatApiError` from `@/utils/errors`; role checks via
`useAuth().user.role` / `useZoneScope()`; primary buttons `className="bg-[#0F172A] hover:bg-slate-800"`;
detail pages handle create mode with `const isCreate = id === 'new' || !id;`.

### Adding a new service file

Paginated CRUD resource (backend returns `{widgets: [...], total, page, page_size, total_pages}`):

```js
// frontend/src/services/widgetService.js
import api from '@/lib/api';
import { createCrudService } from '@/services/serviceFactory';
import { unwrapSingleResponse } from '@/utils/response';

const base = createCrudService('/widgets', 'widgets');   // getAll → {data, total, page, pageSize, totalPages}

const widgetService = {
  ...base,
  archive: async (id) => {
    const response = await api.post(`/widgets/${id}/archive`);
    return unwrapSingleResponse(response);
  },
};

export default widgetService;
```

Simple (array / non-paginated) resource — newer style:

```js
import api from '@/lib/api';

const widgetService = {
  list: (params = {}) => api.get('/widgets', { params }).then(r => r.data),
  create: (data) => api.post('/widgets', data).then(r => r.data),
  update: (id, data) => api.patch(`/widgets/${id}`, data).then(r => r.data),
  delete: (id) => api.delete(`/widgets/${id}`).then(r => r.data),
};

export default widgetService;
```

Always go through `@/lib/api` (it attaches the token and handles 401/5xx). Don't call `axios` directly.

## Common Mistakes to Avoid

- **Forgetting `org_id`** on any query, including lookups by primary key (`select(X).where(X.id == id)`
  without `X.org_id == org_id` leaks across tenants). Several existing helpers do this — don't copy them.
- **Forgetting zone scoping** for list/read endpoints zone managers can reach. Use
  `get_zone_ids_for_user` (`None` means full access; an empty list means "no zones" → return nothing).
  Records with `region_id IS NULL` are out of every zone.
- **Assuming a frontend-hidden action is protected.** Backend role checks are inline and sparse; add one
  when an action must be restricted.
- **Using sync SQLAlchemy** (`session.query`, sync engine) or lazy-loading relationships outside an
  awaited query — use `select()` + `await db.execute()`, and `selectinload()` for relationships you read.
- **Storing signed URLs / public URLs in the DB.** Store the GCS object path; sign on read via
  `services.storage_service.storage_service` (`get_view_url`, `get_signed_url`, `get_download_url`).
- **Per-row queries or per-row URL signing in list endpoints** (N+1). Batch with `IN (...)`. On Cloud Run
  without a key file, each signed URL triggers a credentials refresh network call.
- **Generating asset unit serials with `max()+1`** or touching count fields for `tracking_mode = 'individual'` items.
  Serials come from `utils.asset_units.allocate_serial_block` (one atomic upsert); count flows must call `ensure_count_based`.
  Remember `get_zone_ids_for_user` returns `None` (full access) for `site_manager`: new endpoints must deny that role
  explicitly (`require_read_role` / `require_write_role`), not rely on zone scoping.
- **Relying on `return_status` for "is this issuance still out"** — use
  `quantity_returned < quantity_issued`.
- **Raw SQL against enum columns with lowercase literals** — most native enums store UPPERCASE names.
- **Adding enum values** needs a migration with `ALTER TYPE … ADD VALUE IF NOT EXISTS` inside
  `op.get_context().autocommit_block()`, in the case the column actually stores.
- **Trailing slashes** in frontend calls (`/employees/`) → 404/405 because `redirect_slashes=False`.
- **Declaring `/{id}` before a static sibling path** (this is why `GET /invoices/payments` is broken).
- **Auto-ID generation**: IDs are "max + 1" on a string column; after a new row you must `flush()` before
  generating the next ID in the same transaction.
- **Expecting React Query to refetch** — global `staleTime` is 5 min and `refetchOnMount: false`;
  invalidate every affected key prefix after mutations.
- **Using `keepPreviousData`** — this is React Query v5; use `placeholderData: (prev) => prev` (or
  `keepPreviousData` imported as a function).
- **Using the legacy endpoints**: `/employees/{id}/contracts` POST/PUT/DELETE, `/employees/{id}/upload-photo`,
  `/employees/{id}/upload-document`, `/assets/*`. Use `/contracts/*`, `/employees/{id}/photo`,
  `/employees/{id}/documents`, `/inventory` + `/issuances`.
- **Deleting records with history** — deletes are hard and cascade/fail unpredictably (see API.md);
  prefer status changes.
- **Frontend date defaults** use `new Date().toISOString()` (UTC). Tanzania is UTC+3.
- **Committing secrets/data**: `backend/.env`, `gcs-key.json`, and SQL dumps must not be committed.

## File Naming Conventions

| Area | Convention | Examples |
|---|---|---|
| Backend modules | `snake_case.py` | `daily_logs.py`, `zone_scope.py`, `storage_service.py` |
| Backend routers | plural resource name; prefix kebab-case | `routers/guard_kit.py` → `/guard-kit` |
| Backend models | singular class `PascalCase`, plural `snake_case` table | `DailyLogIncident` → `daily_log_incidents` |
| Migrations | `<12-hex revision>_<slug>.py` | `k7f8a9b0c1d2_two_shift_daily_logs.py` |
| Frontend pages | `PascalCase.js` | `EmployeeDetail.js`, `DailyLogsPage.js` |
| Frontend shared components | `PascalCase.jsx` | `EmployeeAutocomplete.jsx`, `LoadingButton.jsx` |
| shadcn components | `kebab-case.jsx` in `components/ui/` | `alert-dialog.jsx` |
| Services | `camelCaseService.js` | `dailyLogService.js` |
| Hooks | `useCamelCase.js` | `useFilterState.js` |
| Utils / constants | `camelCase.js` | `currency.js`, `userRoles.js` |
| Query keys | kebab/lowercase resource strings | `['daily-logs', params]`, `['employee', id, 'assets-overview']` |
| API JSON | `snake_case` fields both directions | `employee_id`, `page_size` |

## Testing After Changes

Standard checklist:

1. **Backend imports**: from `backend/`, `python -c "import server"` (or restart
   `uvicorn server:app --reload --port 8000`) and check the log for import errors. Startup also runs the
   seed and the contract-expiry check against the configured DB.
2. **Migrations** if models changed: `cd backend && alembic upgrade head`; check `alembic current` equals
   the new head and `alembic heads` shows a single head.
3. **Unit tests**: `cd backend && pytest tests/test_daily_logs_two_shift.py` runs without a server. The
   other `backend/tests/*.py` are HTTP integration tests that need a running backend and
   `REACT_APP_BACKEND_URL` set (and `test_assets.py` targets the dead `/assets` router, so it fails).
4. **Endpoint check** with Thunder Client / Bruno (`Get Zones.bru` exists at repo root) / `/docs`:
   log in via `POST /api/auth/login`, copy `access_token`, send `Authorization: Bearer …`.
5. **Frontend**: `cd frontend && npm run dev` (Vite, default port 5173; set `VITE_API_URL` if the API isn't
   on `http://localhost:8000`) and test the flow end to end; `npm run build` must succeed (catches JSX and
   import errors). Also run `node --test src/utils/response.test.mjs src/utils/labelPrinting.test.mjs src/pages/SiteDetail.test.mjs src/utils/sms.test.mjs`; no browser test runner or lint script exists.
6. **Zone scoping**: repeat the flow as a `zone_manager` user with zones assigned (Users page → role Zone
   Manager → select zones) and confirm out-of-zone data is hidden/refused; also as a ZM with no zones.
7. **Roles**: check at least `admin` and `hr` for any role-gated action you touched.
8. **Browser console**: no errors or React warnings; network tab shows no 4xx/5xx or N+1 request bursts.
9. **Docs**: update the relevant file(s) in `docs/` (and bump `last_updated`).
