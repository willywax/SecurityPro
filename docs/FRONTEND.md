---
last_updated: 2026-12-31
generated_by: codebase analysis
status: auto-generated — keep in sync when making changes
---

# Frontend Reference

React 19 SPA built with Vite 6. Source in `frontend/src/`. Entry `src/main.jsx` →
`QueryClientProvider` → `App.js` (`AuthProvider` → `BrowserRouter` → `Routes`, plus sonner `<Toaster />`).

Build quirks (`frontend/vite.config.js`):
- A custom plugin (`treat-js-files-as-jsx`) runs esbuild with the `jsx` loader on every `.js` file under
  `/src/` — **pages and most components are `.js` files containing JSX**. Newer shared components use
  `.jsx`. Both work.
- Alias `@` → `src/` (also in `jsconfig.json`). Code mixes `@/…` and relative `../` imports.
- There is no `vite.config.ts`, `main.tsx` or TypeScript anywhere.

## Routing

Defined in `src/App.js` (React Router v7). All routes except `/login` and `/forgot-password` are
nested under a layout route: `<ProtectedRoute><DashboardLayout /></ProtectedRoute>` (sidebar + header +
`<Outlet/>`). `ProtectedRoute` only checks that an access token exists (shows a spinner while
`AuthContext.loading`); role restrictions are generally UI-level (sidebar/buttons) and backend-level. `/leave` also
redirects unsupported roles to the dashboard.

| Path | Component | Notes |
|---|---|---|
| `/login` | `Login` | public |
| `/forgot-password` | `ForgotPassword` | public; backend endpoint is a placeholder |
| `/dashboard` | `Dashboard` | renders `ZoneManagerDashboard` when `user.role === 'zone_manager'` |
| `/employees` | `EmployeeList` | |
| `/leave` | `LeavePage` | HR sidebar; admin/director/hr/zone_manager; requests, calendar and drawers |
| `/employees/new` | `EmployeeCreate` | |
| `/employees/:id` | `EmployeeDetail` | 9 tabs |
| `/clients` | `ClientList` | |
| `/clients/new` | `ClientDetail` | create mode (`id === 'new'`) |
| `/clients/:id` | `ClientDetail` | view/edit mode |
| `/sites` | `SiteList` | |
| `/sites/new` | `SiteDetail` | create mode |
| `/sites/:id` | `SiteDetail` | tabs: info, guards, daily-logs; deactivation workflow |
| `/store` | `StorePage` | legacy singleton summary (oldest store); no longer in the sidebar |
| `/stores` | `StoresPage` | one store per region + optional central store; create/edit for admin/director/hr, read-only for ZM |
| `/inventory` | `InventoryList` | |
| `/inventory/new` | `InventoryCreate` | |
| `/inventory/:id` | `InventoryDetail` | bulk items: modals edit, receive, issue (site only), writeoff, adjust. Individual items: count actions hidden, `ItemUnitsPanel` shown |
| `/inventory/guard-kit` | `GuardKitPage` | static segment outranks `/inventory/:id` in RR v7 |
| `/issuances` | `IssuancesPage` | bulk-only issued/returned, separate unit tiles, combined outstanding explicitly includes units |
| `/asset-units` and `/asset-units/:id` | `AssetUnitDetail` | exact code search, timeline, scoped replacement chain |
| `/asset-labels` | `AssetLabelsPage` | filtered labels, A4 layout, test sheet, 500-cap guard |
| `/write-offs` | `WriteOffRegister` | |
| `/asset-types` | `AssetTypesPage` | |
| `/payroll` | `PayrollList` | |
| `/payroll/new` | `PayrollCreate` | tabs: single, bulk |
| `/payroll/:id` | `PayrollDetail` | |
| `/invoices` | `InvoiceList` | |
| `/invoices/new` | `InvoiceCreate` | |
| `/invoices/:id` | `InvoiceDetail` | print via popup window |
| `/zones` | `ZoneList` | |
| `/zones/new` | `ZoneDetail` | create mode |
| `/zones/:id` | `ZoneDetail` | |
| `/regions` | `RegionList` | |
| `/regions/new` | `RegionDetail` | create mode |
| `/regions/:id` | `RegionDetail` | transfer to another zone |
| `/users` | `UsersPage` | content gated to admin/director |
| `/allocations` | `AllocationsPage` | |
| `/daily-logs` | `DailyLogsPage` | |
| `/daily-logs/new` | `SubmitDailyLogPage` | query params `site_id`, `date`, `shift` prefill |
| `/daily-logs/:id` | `DailyLogDetailPage` | |
| `/reports/employees` | `EmployeeReportPage` | `?contractExpiry=7|30` prefills filter |
| `/reports/employees/results` | `EmployeeReportResultsPage` | reads filters from `location.state` |
| `/sms` | `SmsList` | `SmsGate`: admin/director/hr/zone_manager only (others → `/dashboard`; site managers already redirected by `ProtectedRoute`) |
| `/sms/new` | `SmsCompose` | `SmsGate` |
| `/sms/:id` | `SmsDetail` | `SmsGate` |
| `/settings` | inline `PlaceholderPage` | "will be implemented in the next phase" |
| `/` | `<Navigate to="/dashboard">` | |
| `*` | `<Navigate to="/dashboard">` | |

Not routed (dead): `pages/AssetList.js`, `pages/AssetDetail.js` (legacy `/assets` module).

Sidebar (`components/layout/Sidebar.js`) nav items and visibility:
- Top: Dashboard, Employees, Clients, Sites, Zones*, Regions*, Allocations, Daily Logs, Reports.
- "Assets" collapsible group: Stores (read-only for ZM), Inventory, Issuances, Unit search, Labels, Write-off Register*, Asset Types*, Guard Kit*.
- Bottom: Payroll*, Invoices*; Users (only `admin`/`director`, via `USER_MANAGEMENT_ROLES`); Settings*.
- `*` = hidden from `zone_manager`. All other roles see everything (the `allAccess` flag is `true` for all items).

## State Management

### Auth — `src/context/AuthContext.js`
- State: `user`, `organization`, `loading`, `error`. Exposed via `useAuth()` along with `login(email,
  password, rememberMe)`, `logout()`, `forgotPassword(email)`, `isAuthenticated` (=`Boolean(localStorage
  access_token)`), `api`, `apiBaseUrl`.
- On mount: registers the axios 401 handler, then if a token exists calls `GET /auth/me` and
  `GET /organization`; merges JWT claims (decoded client-side with `utils/jwt.decodeJwt`) as fallback for
  `role`/`org_id`. Any failure → `resetAuthState()` (clears tokens, user, org).
- `login` stores `access_token` + `refresh_token` in **localStorage** (keys `access_token`,
  `refresh_token`), sets user, fetches organization, applies org theme.
- Org theming: sets CSS variable `--org-accent-color` on `<html>` from `organization.accent_color`
  (reset to `#3B82F6` on logout).
- `user.role` is the role string (`admin` | `director` | `hr` | `zone_manager` | legacy values).

### Server state — React Query (`src/lib/queryClient.js`)
Global defaults:
```js
queries:   { staleTime: 5 * 60 * 1000, gcTime: 10 * 60 * 1000, retry: 1,
             refetchOnWindowFocus: false, refetchOnMount: false }
mutations: { retry: 1 }
```
Implications: data is considered fresh for 5 minutes and is **not** refetched on remount — freshness
after writes depends entirely on `invalidateQueries` in mutation `onSuccess`. Mutations are retried
once on failure (note: non-idempotent POSTs can be sent twice on network errors).

Per-query overrides in use: `staleTime: 30_000` (IssuancesPage, SiteDetail client search),
`staleTime: 60_000` (ZoneManagerDashboard), `staleTime: 0` (report results),
`placeholderData: previousData => previousData` (IssuancesPage — v5 replacement for
`keepPreviousData`), `refetchInterval: 30000` (notification bell), `enabled:` flags for conditional
fetches.

Query key conventions (not centralized — keys are inline arrays):
- Lists: `['<resource>', { ...filters }]` e.g. `['employees', {page, pageSize, search, ...}]`,
  `['clients', {...}]`, `['sites', {...}]`, `['payroll', {...}]`, `['invoices', {...}]`,
  `['issuances', {...}]`, `['daily-logs', params]`, `['write-offs', {...}]`.
- Dropdown/filter data: `['zones', 'filter']`, `['regions', 'filter', zoneFilter]`,
  `['clients', 'filter']`, `['sites', 'filter']`, `['zones', 'all']` …
- Details: `['employee', id]`, `['client', id]`, `['site', id]`, `['zone', id]`, `['region', id]`,
  `['inventory', id]`, `['daily-log', id]`.
- Detail sub-resources: `['employee', id, 'bank-accounts' | 'referees' | 'next-of-kin' | 'contracts' |
  'employment-history' | 'documents' | 'employment-periods' | 'status-history' | 'allocation-history' | 'transfer-history' |
  'completion' | 'assets' | 'assets-overview' | 'issued-assets']`, `['site', id, 'guards' | 'daily-logs']`.
- Invalidation is by prefix, e.g. `invalidateQueries({ queryKey: ['employees'] })`.
- SMS: everything under `['sms', ...]`: `['sms','settings']`, `['sms','balance']`, `['sms','campaigns',{...}]`,
  `['sms','campaign',id,{page,failedOnly}]`, `['sms','preview',body]` (staleTime 0), `['sms','employee-picker',{...}]`,
  `['sms','client-picker',search]`. Every SMS mutation invalidates `['sms']`.

### URL state — `useFilterState`
List-page filters and page number live in the URL query string (see Key Hooks). Pages define a
`FILTER_DEFAULTS` object; values are always strings (`page: '1'`, `status: 'all'`). Filters and page survive
opening a record and pressing Back, and a refresh. URL values are only requests: the backend still applies
org/zone/site scoping.

URL-persisted list pages: EmployeeList (main list + Former Employees panel), ClientList, SiteList, InventoryList,
IssuancesPage, WriteOffRegister, PayrollList, InvoiceList, ZoneList, RegionList, DailyLogsPage, AllocationsPage,
EventsPage (`page`, `site_id`), UsersPage (`search`, `role`, `status`). Not list filters: GuardKitPage's add-modal
search, EmployeeReportPage (report builder).

EmployeeList Former Employees panel (admin/director/hr only; the panel is not rendered for other roles, so
`section=former` has no effect for them): `section=former` opens it; its filters are `f_search`, `f_reason`,
`f_zone`, `f_from`, `f_to` and its own page `f_page` (the main list keeps `page`).

### Local state
Everything else (forms, modals, edit mode, validation errors) is `useState` inside the page component.
No global store. `sessionStorage` is used once (`contractExpiryDismissed` banner flag in EmployeeList).

## API Integration

### `src/lib/api.js`
- `API_BASE_URL` = `import.meta.env.VITE_API_URL` → else `process.env.REACT_APP_BACKEND_URL`/`VITE_API_URL`
  (only if `process` exists) → else `http://localhost:8000`; trailing slash stripped.
- `api = axios.create({ baseURL: `${API_BASE_URL}/api` })`.
- Request interceptor: adds `Authorization: Bearer <localStorage.access_token>` when present.
- Response interceptor:
  - **401** → `clearTokens()` then the registered `unauthorizedHandler` (AuthContext: reset state +
    `window.location.assign('/login')`). No token refresh attempt.
  - **≥500** → `toast.error(detail || 'Server error')` globally (pages may toast again).
  - Always re-rejects the error.
- Exports: `ACCESS_TOKEN_KEY`, `REFRESH_TOKEN_KEY`, `API_BASE_URL`, `getAccessToken`,
  `getRefreshToken`, `storeTokens`, `clearTokens`, `setUnauthorizedHandler`, `getErrorMessage`, default `api`.

### Error display
- `utils/errors.formatApiError(error, fallback)` — handles string `detail` and FastAPI 422 arrays.
  Used in most mutations: `onError: (e) => toast.error(formatApiError(e, 'Failed to …'))`.
- Some older pages use `error?.response?.data?.detail` inline.
- Query errors render an inline red `<Card>` message; there are no error boundaries.

### Service layer — `src/services/`
- One module per backend router, default-exporting an object of async functions.
- `serviceFactory.createCrudService(resource, listKey)` gives `getAll(params)` (→
  `unwrapListResponse`), `getById`, `create`, `update` (PUT), `delete`. Used by employee, client, site,
  payroll, invoice, user and (dead) asset services, which spread it and add extra methods.
- Newer services are plain objects returning `r.data` directly (inventory, issuance, guardKit,
  assetType, store, writeOff, notification, dailyLog, allocation, dashboard, report, storage, zone,
  region).
- `utils/response.js`: `unwrapListResponse(response, key)` → `{data, total, page, pageSize,
  totalPages}`; `unwrapSingleResponse(response)` → `response.data.data || response.data`.
- Zones/regions services return plain arrays — guard with `Array.isArray()`.
- Some pages still call `api` directly instead of a service: `PayrollCreate`, `PayrollDetail`,
  `InvoiceCreate`, `InvoiceDetail` (and dead `AssetDetail`).

## Key Hooks

| Hook | File | What it does |
|---|---|---|
| `useFilterState(defaults, {pageKey='page'})` | `hooks/useFilterState.js` | Reads/writes filter values in the URL via `useSearchParams` (`replace: true`, so filter changes don't create history entries). Returns `{filters, setFilter(key, value), setFilters(updates), clearFilters(), hasActiveFilters}`. Values equal to the default, `''`, `null` or `undefined` are removed from the URL. Only keys present in `defaults` are read. If `defaults` has `pageKey`, an invalid value (`abc`, `0`, `-1`) is read as the default, and changing any other key resets the page unless the same call sets it. `clearFilters` removes only this hook's keys (several instances can share one URL). `hasActiveFilters` ignores the page key. Values are strings; there are no multi-select list filters yet (use comma-separated if one is added). Used by every list page (see "URL-persisted list pages"). |
| `useZoneScope()` | `hooks/useZoneScope.js` | `{isZoneScoped: role === 'zone_manager', isFullAccess: role in {admin, director, hr}}` — mirrors backend `ALL_ACCESS_ROLES`. Used by DailyLogsPage and EmployeeReportPage to hide zone filters. |
| `useSubmit(fn, {onSuccess, onError})` | `hooks/useSubmit.js` | Loading-state wrapper for async submits with double-submit guard. **Currently unused** (pages use `useMutation`). |
| `useAuth()` | `context/AuthContext.js` | Auth state/actions (see above). |
| `useToast()` / `toast` | `hooks/use-toast.js` | shadcn toast hook. **Not used** — the app uses `toast` from `sonner`. |

There is no `usePermission` hook; role checks are inline (`user?.role === 'zone_manager'`,
`USER_MANAGEMENT_ROLES.has(user?.role)`, local `Set`s such as `APPROVER_ROLES` in SiteDetail and
`EXTEND_ALLOWED_ROLES` in EmployeeDetail that duplicate backend constants).

## Component Patterns

### Directory overview
- `components/ui/` — 47 shadcn/ui components (Radix + Tailwind + `cva`): accordion, alert(-dialog),
  avatar, badge, button, calendar, card, checkbox, command, dialog, drawer, dropdown-menu, empty-state,
  form, input, label, pagination, popover, progress, select, sheet, skeleton, sonner, switch, table,
  tabs, textarea, toast/toaster, tooltip, etc. Config in `frontend/components.json`.
- `components/layout/` — `DashboardLayout` (fixed 64-px-wide sidebar on `lg`, slide-in drawer on
  mobile, sticky header, `<main className="p-4 lg:p-6"><Outlet/></main>`), `Sidebar`, `Header`
  (mobile menu button, non-functional search input, `NotificationBell` dropdown polling every 30 s;
  clicking a notification marks it read and navigates to `action_url`).
- `components/common/` — `LoadingButton` (Button + spinner, disabled while loading; used in
  EmployeeDetail, GuardKitPage), `DeleteButton` (two-step confirm; unused).
- `components/forms/labeled-fields.jsx` — `LabeledInputField`, `LabeledTextareaField`,
  `LabeledSelectField` (label + control + red error text); used only in EmployeeDetail.
- `components/EmployeeAutocomplete.jsx` — cmdk combobox over a preloaded employee array (search by
  name / employee_id / guard_no, optional "none" option). Used in PayrollCreate, UsersPage, ZoneDetail.
- `components/employees/ProfileCompletionWidget.jsx` — circular progress + expandable 8-section
  breakdown; exports `SECTION_TAB_MAP`, `getTabCompletionPercent`, `TabStatusIcon` used by EmployeeDetail
  tab headers.
- `components/inventory/ItemUnitsPanel.jsx` — Units tab of an individually tracked item (used by InventoryDetail): per-store
  × status table from `GET /asset-units/summary`, paginated unit list with status/code search, and (admin/director/hr only)
  Register units (shows the new codes with a copy button), Write off (reason ≥ 10 chars), Replace, and a per-unit History
  modal (events). Query keys: `['asset-units', 'summary', itemId]`, `['asset-units', 'list', params]`, `['asset-unit', id]`;
  every mutation invalidates `['asset-units']`, `['asset-unit']`, `['stores']`, `['inventory']`.
- **Phase 2 UI (individually tracked units, issued and returned by code)**:
  - `components/employees/IssueUnitsPanel.jsx` — replaces the quantity form in the Assets tab when the picked item is individual. Typed, pasted
    or range-expanded codes (`utils/unitCodes.js`: `RIF-DSM-0001..0010`, upper-cased, duplicates/bad ranges reported), clickable in-store units of the
    chosen store (default: the guard's region store), server check through `POST /asset-units/lookup` (green = issuable, red = not found / not in
    store / other item, amber = other region, never blocked), local issue date (`utils/localDate.js`, max today), submit disabled until every code
    can be issued. Mutation `assetUnitService.issue`.
  - `components/employees/HeldUnitsTable.jsx` — units the guard holds (code, item, kit badge, size, issue date, condition, per-unit Return), shown
    under the count-based "Current Assets" table. Data: `active_units` of the assets overview.
  - `components/employees/UnitHandlingList.jsx` (+ `buildUnitPayload`, `unitProblem`) — per-unit Returning / Mark Absconded / Not yet with condition
    (good, fair, poor, damaged, lost), shared return date and receiving store (blank = the guard's region store). Used by the **Return Assets**
    modal (units next to count lines; payload `unit_returns`, `unit_absconded`, `unit_return_date`, `unit_receiving_store_id`) and by step 2 of the
    **offboard** wizard. An absconded departure skips step 2 and warns that every held unit is marked absconded (holder stays on record).
  - Roles (cosmetic, the backend decides): `UNIT_ISSUE_ROLES` (admin, director, hr, zone_manager) see Return; `UNIT_ABSCOND_ROLES` (admin, director,
    hr) also see Mark Absconded and may offboard a guard holding units. A zone manager opening the offboard wizard for a guard with units sees a note
    to return them first or ask admin/director/HR.
  - `ItemUnitsPanel` (InventoryDetail → Units): tiles Registered / In store / Issued / Damaged / **Lost** / **Absconded** / Written off / Value on hand
    from the derived `ItemResponse` (`registered_count` always equals their sum), a "Held by" column, and (admin/director/hr) Return, Absconded,
    **Recover** (lost/absconded units) and Write off (now also from lost/absconded). `InventoryList` shows "N lost · N absconded" next to individual items.
  - Query keys invalidated after unit mutations: `['employee', id]` (covers `assets`, `assets-overview`, `issued-assets`), `['employees']`, `['inventory']`,
    `['asset-units']`, `['asset-unit']`. Dates sent are the user's local date, never `toISOString()` (KI-19).
  - Not click-tested in a browser (KI-56); `npm run build` passes.
- `components/ProtectedRoute.js`.

### Forms
- Hand-rolled controlled forms: `const [formData, setFormData] = useState(emptyForm)`,
  `updateField(field, value)` clears that field's error, `validateForm()` builds an `errors` object and
  returns boolean, then `saveMutation.mutate(payload)`. **react-hook-form/zod are installed but unused.**
- Client-side validation duplicates backend rules: Tanzanian phone regex
  `/^(\+255|0)[67]\d{8}$/`, email regex, required fields.
- Empty strings are converted to `null` before sending (`cleanPayload` / `normalizePayload`).
- Detail pages double as create pages: `const isCreate = id === 'new' || !id;` → `editing` starts true;
  create → `navigate('/<resource>/<newId>')` on success.
- Save buttons show `Loader2` + "Saving..." while `mutation.isPending`.

### Modals
- Mostly **hand-rolled overlays** (`fixed inset-0 bg-black/50 …` divs toggled by `useState`) —
  EmployeeDetail (offboard 3-step wizard, rehire, return, photo, upload, extend, terminate), SiteDetail
  (assign, transfer, remove, request/approve/reject deactivation), InventoryDetail (`modal` state
  string: edit | receive | issue | writeoff | adjust).
- shadcn `Dialog` in GuardKitPage and UsersPage; shadcn `AlertDialog` for delete confirmation in
  PayrollDetail and InvoiceDetail. `window.confirm` in AssetTypesPage, GuardKitPage, EmployeeDetail
  (documents).
- ClientDetail and SiteDetail **delete immediately without confirmation**.

### Loading states
- Page-level: centered `<Loader2 className="w-8 h-8 animate-spin text-slate-400" />` while
  `isLoading`.
- Inline/section: small spinners, or pulse placeholders (`h-10 bg-slate-100 rounded animate-pulse`)
  in ClientDetail sites table.
- shadcn `Skeleton` is used only in EmployeeReportResultsPage.
- Empty states: dashed-border `Card` with a lucide icon, title, hint and a primary action button.

### Errors & notifications
- `toast.success(...)` / `toast.error(formatApiError(...))` from `sonner` after every mutation.
- Global 5xx toast from the axios interceptor.

### Lists
- shadcn `Table` inside `bg-white rounded-lg border` wrapper; rows clickable (`navigate` to detail).
- Pagination: manual Prev/Next buttons with "Page X of Y", driven by `filters.page` in the URL
  (shadcn `pagination` component is unused). Page sizes vary per page (e.g. clients 10).
- Search inputs debounced 300 ms with `useEffect` + `setTimeout` (ClientList, EmployeeList).
- Status badges via local `statusColors` maps (Tailwind `bg-*-100 text-*-700 border-*-200`).

### Styling conventions
- Tailwind utility classes; primary color hard-coded as `bg-[#0F172A] hover:bg-slate-800`
  (slate-900). Font Inter (Google Fonts, weight 600 in `index.html`).
- Page wrapper `<div className="space-y-6">`, header `text-2xl font-bold tracking-tight text-slate-900`
  + `text-slate-500 text-sm mt-1` subtitle.
- Many elements carry `data-testid` attributes (from emergent.sh test tooling).
- Currency: `formatTZS(amount)` → `TZS 1,234,567` (`utils/currency.js`); some pages format inline.
- Dates: `toLocaleDateString('en-GB', …)` or default locale; date inputs use native
  `<input type="date">` and default to `new Date().toISOString().split('T')[0]` (UTC date).

### Naming conventions
- Pages: `PascalCase.js` (`EmployeeDetail.js`, `DailyLogsPage.js` — suffix `Page` is inconsistent).
- Newer shared components: `PascalCase.jsx`; shadcn: `kebab-case.jsx`.
- Services: `camelCaseService.js` default-exporting a `camelCaseService` object.
- Hooks: `useCamelCase.js` (shadcn's `use-toast.js` is kebab-case).
- Constants: `SCREAMING_SNAKE_CASE` exports in `constants/`.

## Pages Index

| Page component | Route | What it does | Key API calls | State |
|---|---|---|---|---|
| `Login` | `/login` | Email/password form, show-password, remember-me (ignored by backend), link to forgot password; navigates to `/dashboard` | `POST /auth/login`, `GET /organization` (via AuthContext) | local |
| `ForgotPassword` | `/forgot-password` | Email form; shows success message | `POST /auth/forgot-password` | local |
| `Dashboard` | `/dashboard` | Admin dashboard: 4 stat cards, recent activity, quick actions, 7-day contract-expiry alert (full-access roles), active users, unassigned guards. Zone managers get `ZoneManagerDashboard` | `GET /dashboard`, `GET /reports/contract-expiry` | RQ |
| `ZoneManagerDashboard` | (inside `/dashboard`) | Zone summary cards, today's two-shift log status per site with "Submit/Complete" links, allocation gaps, "No Zones Assigned" state | `GET /dashboard/zone-manager` | RQ (staleTime 60 s) |
| `EmployeeList` | `/employees` | Table with photo, IDs, status, availability, zone/region, kit score, completion %; filters status/availability/zone/region/kit/completion; sort by completion; 30-day contract-expiry banner (dismissable per session) linking to report | `GET /employees`, `GET /zones`, `GET /regions?zone_id`, `GET /reports/contract-expiry` | RQ + URL filters |
| `EmployeeCreate` | `/employees/new` | Sections: Basic, Contact, Employment; region select | `GET /regions?status_filter=active`, `POST /employees` | local |
| `EmployeeDetail` | `/employees/:id` | Header (photo upload/refresh/delete, status, offboard/rehire buttons), completion widget, tabs: profile, history (employment timeline: periods with status-change events, via `components/employees/EmploymentTimeline.jsx`, + previous employers), header shows "Employment Period N of N", bank, referees, nextofkin, contracts (create/renew/extend/edit/terminate), assets (kit status + issue form + bulk return/abscond), documents (GCS upload/list/delete), allocation (site history + transfers). 3-step offboard wizard | ~14 queries on mount: employee, regions, bank, referees, NOK, issued-assets, assets, assets-overview, contracts, employment-history, documents, employment-periods, status-history, allocation history, transfers, completion; mutations to employees/*, contracts/*, storage endpoints | RQ + large local state |
| `ClientList` | `/clients` | Paginated table (10/page), search, status filter | `GET /clients` | RQ + URL filters |
| `ClientDetail` | `/clients/new`, `/clients/:id` | View/edit client; sites table with summary counts and "Add Site" (`/sites/new?client_id=`) | `GET /clients/:id`, `GET /clients/:id/sites`, `POST/PUT/DELETE /clients` | RQ + local form |
| `SiteList` | `/sites` | Paginated table; filters search/client/status/zone→region | `GET /sites`, `GET /clients`, `GET /zones`, `GET /regions` | RQ + URL filters |
| `SiteDetail` | `/sites/new`, `/sites/:id` | Site form (client combobox listing up to 100 clients on open, with server search, region select), tabs: info, guards (assign/transfer/remove), daily-logs; deactivation request/approve/reject/reactivate banners & modals | `GET /sites/:id`, `GET /clients?search`, `GET /regions`, `GET /allocations/sites/:id/guards`, `GET /allocations/available-guards`, `GET /sites?search&status_filter=active`, `GET /daily-logs/sites/:id`, site + allocation mutations | RQ + local |
| `StorePage` | `/store` | Legacy: oldest store info + summary totals; edit form | `GET/PATCH /store` | RQ |
| `StoresPage` | `/stores` | Stores table (region + code, tracked-unit count, status); add/edit form with region select (taken regions and a second central store are disabled). Write actions only for admin/director/hr; ZM sees only stores of their zones | `GET/POST /stores`, `PATCH /stores/:id`, `GET /regions` | RQ (`['stores']`) + local |
| `InventoryList` | `/inventory` | Items table with counts/value; filter by type/status; "Add" hidden for ZM; "Individual · CODE" badge on individually tracked items (their numbers are derived from the units' statuses; store totals still exclude units, KI-49) | `GET /inventory`, `GET /asset-types` | RQ + URL filters |
| `InventoryCreate` | `/inventory/new` | New item form incl. inline "new asset type"; admin/director/hr also get Tracking (bulk/individual), short code and (when >1 store) store select. Individual needs a short code and starts at 0 stock | `GET/POST /asset-types`, `GET /stores`, `POST /inventory` | RQ + local |
| `InventoryDetail` | `/inventory/:id` | Item stats, transactions ledger, issuances list; modals edit/receive/issue-to-site/write-off/adjust (all hidden for ZM). Edit also changes tracking mode and short code (admin/director/hr). **Individually tracked items** hide the count actions, stats and ledger tabs and show `ItemUnitsPanel` | `GET /inventory/:id`, `/transactions`, `/issuances`, `GET /sites`, `POST /issuances`, `POST /inventory/:id/{receive,write-off,adjust}`, `PATCH` | RQ + local |
| `IssuancesPage` | `/issuances` | Paginated issuance list with status/type filters, overdue flag, return modal | `GET /issuances/paginated`, `POST /issuances/:id/return` | RQ (`placeholderData`) + URL filters |
| `WriteOffRegister` | `/write-offs` | Write-off table with total value; filters reason/date range | `GET /write-offs` | RQ + URL filters |
| `AssetTypesPage` | `/asset-types` | CRUD table for asset types | `/asset-types` CRUD | RQ |
| `GuardKitPage` | `/inventory/guard-kit` | "Standard Guard Kit" table; add item dialog; required toggle; delete | `GET /guard-kit`, `GET /inventory`, guard-kit mutations | RQ |
| `PayrollList` | `/payroll` | Paginated payroll table; filters month/status/zone | `GET /payroll`, `GET /zones` | RQ + URL filters |
| `PayrollCreate` | `/payroll/new` | Tabs: single entry (employee autocomplete → prefills base salary from active contract) and bulk entry (grid of active employees) | `GET /employees?page_size=100&status_filter=active`, `GET /employees/:id/active-contract`, `GET /zones`, `POST /payroll`, `POST /payroll/bulk` | local (direct `api` calls) |
| `PayrollDetail` | `/payroll/:id` | View/edit; Approve (draft→approved), Mark Paid (approved→paid), Delete (draft, AlertDialog) | `GET/PUT/DELETE /payroll/:id` | local (direct `api`) |
| `InvoiceList` | `/invoices` | Paginated invoices; filters client/status/month | `GET /invoices`, `GET /clients` | RQ + URL filters |
| `InvoiceCreate` | `/invoices/new` | Client select → active sites of client; line items grouped by site; live totals | `GET /clients?page_size=100`, `GET /sites?client_id&status_filter=active`, `POST /invoices` | local (direct `api`) |
| `InvoiceDetail` | `/invoices/:id` | View/edit items; status buttons (draft→sent, sent→paid/overdue, overdue→paid); delete draft; Print/Download builds an HTML invoice with org bank details in a popup and calls `print()` | `GET /invoices/:id`, `GET /organization`, `PUT /invoices/:id`, `PUT /invoices/:id/status`, `DELETE` | local (direct `api`) |
| `ZoneList` | `/zones` | Zones table with counts and managers; status filter | `GET /zones` | RQ + URL filters |
| `ZoneDetail` | `/zones/new`, `/zones/:id` | Zone form, regions list, zone managers (employees titled "Zone Manager") | `/zones` CRUD, `/zones/:id/managers`, `GET /regions?zone_id`, `GET /employees` | RQ |
| `RegionList` | `/regions` | Regions table; filters zone/status | `GET /regions`, `GET /zones` | RQ + URL filters |
| `RegionDetail` | `/regions/new`, `/regions/:id` | Region form (incl. **Region Code**, 2-4 letters, uppercased client-side, omitted when empty; locked by the server once units exist), employees/sites lists, transfer history, "Transfer Region to Another Zone" | `/regions` CRUD, `POST /regions/:id/transfer`, `GET /zones` | RQ |
| `UsersPage` | `/users` | Users table with search/role/status filters; create/edit dialog with role, linked employee (autocomplete of active employees not linked elsewhere), zone multi-select for zone_manager | `GET /users?page_size=100`, `POST/PUT /users`, `GET/POST /users/:id/zones`, `GET /employees`, `GET /zones` | RQ + local |
| `AllocationsPage` | `/allocations` | Pick a zone → per-site guard lists and counts; available guards panel | `GET /zones`, `GET /allocations/zones/:id/overview`, `GET /allocations/available-guards` | RQ + URL filter |
| `DailyLogsPage` | `/daily-logs` | Card list of logs (site, zone, date, morning/evening ✓/✗, present/total, incidents, submitter, "Complete Log"); filters status/zone(full-access only)/site/date range | `GET /daily-logs` (unpaginated), `GET /zones`, `GET /sites` | RQ + URL filters |
| `SubmitDailyLogPage` | `/daily-logs/new` | Site + date → checks existing log; shift toggle; per-guard shift assignment + status + notes; incidents; "Save <shift> Shift" | `GET /sites`, `GET /allocations/sites/:id/guards`, `GET /daily-logs/check`, `POST /daily-logs` | RQ + local |
| `DailyLogDetailPage` | `/daily-logs/:id` | Morning/evening shift cards with attendance tables and summaries, incidents, "Complete <missing> Shift" | `GET /daily-logs/:id` | RQ |
| `EmployeeReportPage` | `/reports/employees` | Filter builder (zones/regions/sites/clients/statuses/contract expiry/disciplinary/assets) + field-group toggles + preview; navigates to results with state | `GET /zones`, `/regions`, `/sites`, `/clients`, `POST /reports/employees` (preview) | RQ + local |
| `EmployeeReportResultsPage` | `/reports/employees/results` | Full report table, Export CSV (client-side Blob), Print (`window.print()`); redirects back if no state | `POST /reports/employees` | RQ (staleTime 0) |
| `SmsList` | `/sms` | Campaign history: search, status, created from/to, page in the URL; status badges, recipients/sent/failed counts; balance chip (admin/director/hr); test-mode banner; polls every 10 s while a listed campaign is queued/sending | `GET /sms/campaigns`, `GET /sms/settings`, `GET /sms/balance` | RQ + URL filters |
| `SmsCompose` | `/sms/new` | 1 Recipients tabs (Employees: type/zone/region/site/unallocated filters, searchable checkbox list with load-more, "select all matching" = send the filter; Clients: searchable; Manual: paste numbers) · 2 Message (placeholder buttons, live characters/parts/Unicode warning) · 3 Now/Schedule (`datetime-local`, browser time zone shown) · 4 Review = debounced `POST /sms/preview` (counts, left-out list + CSV, first 3 rendered messages); confirm dialog with the recipient count; sends `confirm=true`. Zone managers: Employees tab only, region list limited to their zones, note shown | `GET /sms/settings`, `POST /sms/preview`, `POST /sms/campaigns`, `GET /employees`, `GET /allocations/sites/:id/guards` (site filter), `GET /clients`, `GET /zones`, `GET /regions`, `GET /sites` | RQ + local |
| `SmsDetail` | `/sms/:id` | Summary stats, message, recipient table (server-paged, "Failed only" switch in the URL), CSV export of all/failed messages, Cancel (queued, nothing attempted; confirm dialog), Continue sending (`/process`); polls every 10 s while in progress | `GET /sms/campaigns/:id`, `POST /sms/campaigns/:id/cancel`, `POST /sms/campaigns/:id/process` | RQ + URL filters |
| `AssetList` / `AssetDetail` | — (unrouted) | Legacy per-asset module | `/assets` (unregistered) | dead |

## Services Index

| Service file | Endpoints called |
|---|---|
| `allocationService.js` | `GET /allocations/available-guards`, `POST /allocations/sites/:siteId/allocate`, `POST /allocations/employees/:employeeId/transfer`, `DELETE /allocations/sites/:siteId/allocations/:employeeId`, `GET /allocations/sites/:siteId/guards`, `GET /allocations/employees/:employeeId/history`, `GET /allocations/employees/:employeeId/transfers`, `GET /allocations/zones/:zoneId/overview` |
| `assetService.js` | *(dead)* CRUD `/assets`, `GET /assets/:id/issuances`, `POST /assets/:id/issue`, `PUT /assets/issuances/:id/return` |
| `assetTypeService.js` | `GET/POST /asset-types`, `PATCH/DELETE /asset-types/:id` |
| `clientService.js` | CRUD `/clients` (factory), `GET /clients/:id/sites` |
| `dailyLogService.js` | `POST /daily-logs`, `GET /daily-logs`, `GET /daily-logs/:id`, `GET /daily-logs/check`, `GET /daily-logs/sites/:siteId` |
| `dashboardService.js` | `GET /dashboard`, `GET /dashboard/zone-manager` |
| `employeeService.js` | CRUD `/employees` (factory, with `normalizeEmployee` adding `full_name`, `address`, `date_joined`, `date_left`, `id_number`, and `mapEmployeePayload` for create/update); `POST /employees/:id/upload-photo` (legacy, unused); bank-accounts, referees, next-of-kin GET/POST/DELETE; `GET /employees/:id/issued-assets`, `/assets`, `/assets/overview`; `POST /employees/:id/assets/issue`, `/assets/bulk-return`; `GET /employees/:id/contracts`, `/active-contract`; `POST /contracts`, `PATCH /contracts/:id`, `POST /contracts/:id/terminate`, `/renew`, `/extend`, `POST /contracts/run-expiry-check`; legacy `saveContract` (POST/PUT `/employees/:id/contracts`) and `deleteContract` (unused); employment-history GET/POST/DELETE; `GET /employees/:id/documents`; legacy `uploadDocument` → `POST /employees/:id/upload-document` (broken endpoint, unused); `DELETE /employees/:id/documents/:docId`; `POST /employees/:id/offboard`, `/rehire`; `GET /employees/:id/employment-periods`, `/status-history`, `/completion` |
| `guardKitService.js` | `GET/POST /guard-kit`, `PATCH/DELETE /guard-kit/:id` |
| `inventoryService.js` | `GET/POST /inventory`, `GET/PATCH/DELETE /inventory/:id`, `POST /inventory/:id/receive`, `/write-off`, `/adjust`, `GET /inventory/:id/transactions`, `/issuances` |
| `invoiceService.js` | CRUD `/invoices` (factory), `PUT /invoices/:id/status` |
| `issuanceService.js` | `GET /issuances`, `GET /issuances/paginated`, `POST /issuances`, `POST /issuances/:id/return`, `GET /employees/for-issuance` |
| `notificationService.js` | `GET /notifications`, `GET /notifications/unread-count`, `PATCH /notifications/:id/read`, `PATCH /notifications/read-all` |
| `paymentService.js` | *(unused)* `GET /invoices/payments` (broken route), `POST /invoices/payments` |
| `payrollService.js` | CRUD `/payroll` (factory, list key `payrolls`), `POST /payroll/bulk` |
| `regionService.js` | `GET /regions?zone_id&status_filter`, `GET/PUT/DELETE /regions/:id`, `POST /regions`, `POST /regions/:id/transfer` |
| `reportService.js` | `POST /reports/employees`, `GET /reports/contract-expiry` |
| `serviceFactory.js` | `createCrudService(resource, listKey)` |
| `siteService.js` | CRUD `/sites` (factory), `POST /sites/:id/request-deactivation`, `/approve-deactivation`, `/reject-deactivation`, `/reactivate` |
| `storageService.js` | `POST/GET/DELETE /employees/:id/photo`, `GET/POST /employees/:id/documents`, `DELETE /employees/:id/documents/:docId`, `GET /files/signed-url` |
| `storeService.js` | `GET /store`, `PATCH /store` (legacy singleton) |
| `storesService.js` | `GET/POST /stores`, `GET/PATCH /stores/:id` |
| `assetUnitService.js` | `GET /asset-units`, `GET /asset-units/summary`, `GET /asset-units/:id`, `POST /asset-units/register`, `POST /asset-units/:id/replace`, `POST /asset-units/:id/write-off` |
| `userService.js` | CRUD `/users` (factory), `GET/POST /users/:id/zones` |
| `writeOffService.js` | `GET /write-offs` |
| `zoneService.js` | `GET /zones?status_filter`, `GET/PUT/DELETE /zones/:id`, `POST /zones`, `POST /zones/:id/managers`, `DELETE /zones/:id/managers/:managerId` |
| `smsService.js` | `GET /sms/settings`, `GET /sms/balance`, `POST /sms/preview`, `POST /sms/campaigns`, `GET /sms/campaigns`, `GET /sms/campaigns/:id` (+ `allMessages` pages 500 at a time for CSV), `POST /sms/campaigns/:id/cancel`, `POST /sms/campaigns/:id/process` |

## Utils & Constants

| File | Exports |
|---|---|
| `utils/currency.js` | `formatTZS(amount)` |
| `utils/errors.js` | `formatApiError(error, fallback)` |
| `utils/fileSize.js` | `formatFileSize(bytes)` → "512 B" / "24.5 KB" / "2.3 MB" |
| `utils/jwt.js` | `decodeJwt(token)` — base64url payload decode, no verification |
| `utils/response.js` | `unwrapListResponse(response, key)`, `unwrapSingleResponse(response)` |
| `utils/sms.js` | Pure, no imports (tested by `utils/sms.test.mjs`): `normalizePhone` (mirrors backend), `parseManualNumbers`, `countSegments` / `nonGsmCharacters` (GSM-7 160/153, Unicode 70/67), `renderTemplate`, `insertPlaceholder`, `buildRecipients` / `hasAnyRecipient`, `toCsv` (quotes + formula guard) / `downloadCsv`, `localInputToIso`, `describeTimeZone`, `minScheduleInput`, `isInProgress`, status style maps |
| `lib/utils.js` | `cn(...classes)` = `twMerge(clsx(...))` |
| `constants/userRoles.js` | `USER_ROLE_OPTIONS` (admin, director, hr, zone_manager), `USER_ROLE_LABELS` (incl. legacy), `USER_MANAGEMENT_ROLES = Set(['admin','director'])`, `SMS_ROLES` (admin, director, hr, zone_manager), `SMS_BALANCE_ROLES` (admin, director, hr) |
| `constants/contactOptions.js` | `RELATIONSHIP_OPTIONS` (14), `ID_TYPE_OPTIONS` (5) — must match backend enums |

## Site-manager additions (2026-11-03)

- `hooks/usePermission.js` exposes `isSiteManager(role)`, `isZoneManager(role)`, `hasPermission` and `usePermission`. `components/PermissionGate.jsx` hides restricted actions, supplementing existing inline role checks.
- `ProtectedRoute` restricts site managers to sites/employees read routes, daily logs and events, redirecting other routes to `/sites`. Sidebar shows only My Sites, My Site Staff, Daily Logs and Events.
- Employee/site list create actions and detail mutations are hidden. Site guards are read-only; Submit Log and Create Event remain available. Employee asset holdings remain visible without the issuance form.
- UsersPage includes Site Manager in role choices and an Assign Sites multi-select; `userService` uses GET/PATCH `/settings/users/:id/sites`. Loading/error states prevent overwriting assignments before they are loaded. `siteService.getOptions` exhausts pagination.
- New `EventsPage` at `/events` uses `eventService` for scoped paginated lists and creation. Site detail links to `/events?site_id=...`.
- AuthContext clears React Query on login/logout so cached organization-wide data cannot leak to a subsequent scoped user.


### List response compatibility (2026-11-04)
`unwrapListResponse` preserves pagination when a response exposes a `data` array alongside a resource key (employees). It also supports nested envelopes and bare arrays. Regression check: `node --test src/utils/response.test.mjs`.


## Phase 3 Stage B — units, labels and totals (2026-11-06)

- `/stores` displays registered (all statuses), owned, issued, lost, absconded and owned value separately. Owned means in_store + issued + damaged; lost/absconded are excluded. The legacy `/store` also displays separate lost/absconded counters.
- Issuances issued/returned quantities are explicitly “Count items”; unit outstanding and value have their own tiles. Combined outstanding labels say “includes units”. The table remains count-item issuance rows.
- `AssetUnitDetail` uses `assetUnitService.byCode/get`: exact code search resolves the newest visible generation, shows plain “Not found” for 403/404, and links the scoped replaced-from chain and successor. Events show dates, actor, holder, store, conditions, status changes and notes.
- `AssetLabelsPage` uses `/asset-units/labels` with URL filters for item, store, status, code/serial search, series and serial range. Written-off rows require explicit selection. A visible “Selection truncated, narrow your selection” warning and disabled print button block partial batches above 500; the print function independently enforces this cap. Loading/error/invalid selections cannot print.
- `LabelPrintControls` is shared with the registration/replacement result dialog, which prints the exact returned batch without refetching a broader code range. `Print test sheet` creates exactly one page of dummy SAMPLE labels (`SMP-XXX-0001` etc.) and never creates records.
- A4 layout defaults: 3 columns × 8 rows, 63.5 × 33.9 mm labels, 12.9 mm top/bottom and 9.75 mm left/right margins. Rows, columns, dimensions and all four margins are configurable; fit and numeric validation prevent invalid pages. Valid settings persist under localStorage `securitypro.label-layout.v1`; blocked/corrupt storage falls back safely. Print at 100%, A4 portrait, no browser headers/footers.
- Labels are text-only for manual typing: the complete unit code is the main element in bold monospace (20 pt at the default layout, scaled to fit narrower labels or longer codes). Item name is below, shortened to 48 characters and visually ellipsized to fit; size appears on its own line. SAMPLE markers remain separate from the code. No QR generation or QR dependency remains; scanning is cancelled, not planned.
- Reconciliation cells show codes and sizes; former employees' issued units and separate lost/absconded sections appear on screen and in the cloned print report. CSV remains the backend export.
- Unit/employee asset mutations refresh `asset-units`, `issuances`, `dashboard`, `store`, `stores` plus existing detail/inventory/employee keys.
- Checks: `npm run build`; `node --test src/utils/labelPrinting.test.mjs src/utils/response.test.mjs`. Print checks cover calibration pagination, cap rejection before opening a window, escaping, complete codes, truncated names, size display and settings validation.
- **Not click-tested** as admin or zone_manager. **Real A4 print not verified**. Phase 4 is not planned; unit codes are typed by hand.


## Guard leave UI

`pages/LeavePage.js` uses the existing Sheet, tabs, employee picker, React Query and URL-filter patterns.
Shared UI is in `components/leave/`; date, filtering and permission helpers are in `utils/leave.js`.
The page has request and calendar views, summary filters, request creation, decisions, relief cover and
return confirmation. Calendar dates use Africa/Dar_es_Salaam; inclusive day arithmetic is timezone-safe.
Payroll and entitlement UI are intentionally absent.

Existing API limitations and frontend handling:
- No summary/month/search/zone/site endpoint filters: all request pages are loaded before local counts,
  filtering and month rendering. This is accurate for the fetched snapshot but can become expensive
  for large organisations; server-side summaries/filtering would be a future backend improvement.
- No enriched list or batch cover endpoint: employee/site/type lookups provide labels; cover is fetched
  for visible rows. Site labels and filters explicitly mean **current site**, not a historical snapshot.
- Timeline actor names and return recording user/time are unavailable to these roles. The UI shows the
  current user's name when known and explicitly labels unavailable information; it does not invent it.
- Request and cover creation are separate operations. A failed cover assignment retains the saved
  request and retries only the cover write, preventing duplicate requests.
- Documents use the existing employee document upload and signed-URL APIs.

Fast checks (from `frontend/`):
```sh
node --test src/utils/leave.test.mjs src/utils/response.test.mjs src/utils/labelPrinting.test.mjs src/pages/SiteDetail.test.mjs
npm run build
```
Browser checks require Python Playwright and Edge or installed Playwright Chromium. Run Vite with
`npm run dev -- --host 127.0.0.1 --port 5179 --strictPort`, then `python tests/leave_browser.py`.
The browser suite intercepts all API requests with synthetic fixtures and performs no live backend
writes. It checks Zone Manager and HR at 375, 768 and 1440 pixels; screenshots and the report go to
ignored `frontend/test-results/leave/`. These checks supplement, rather than replace, live integration
validation against the documented API.

### Guard leave on other pages (part 2, 2026-12-17)

Shared code: `components/leave/useLeave.js` (query hooks, `invalidateLeave` key list, Tanzania today),
`components/leave/EmployeeLeave.jsx` (banner, Leave tab, offboarding warning), `components/leave/SiteLeave.jsx`
(site guard cover line, picker helpers), helpers `currentLeave`, `leaveOn`, `allocationLeave`, `leaveCancelledByOffboarding`,
`splitRoster` in `utils/leave.js`. `LeaveRequestDrawer` takes `defaultEmployeeId`; `LeaveDetailsDrawer` takes `initialMode`
(`return` | `reliever`). Leave queries run only for admin/director/hr/zone_manager; site managers see server flags only.

- Employee list: "On leave" (amber) / "Overdue return" (red) badge next to the status; Status filter option "On leave" sends
  `on_leave=true` (includes overdue returns).
- Employee page: banner "On leave until 12 Jan · Reliever: {name}" (red "Return overdue · leave ended …" when overdue);
  Confirm return for admin/director/hr opens the details drawer on the return form. Guards get a Leave tab (history, Request leave
  with the guard prefilled). Offboarding step 1 and the confirm step list leave starting after the last working date
  (cancelled by the server) and note that future relief cover is released.
- Site page, Guards tab: guards on leave stay listed, muted, with "Reliever: {name} · dates" or amber "Uncovered" + Assign reliever
  (not offered once overdue). Booked, requested or overdue leave shows as a note. Transfer stays available: the server refuses it only when
  relief cover is booked at the site, and the reason shows in the dialog.
- Site Assign Guard picker: guards on leave on the chosen start date (`on_leave=true` list) are shown disabled ("On leave until 22 Dec");
  guards with later leave can be chosen and carry a note ("Leave booked from 28 Dec").
- Daily log submit: rows come from `GET /allocations/sites/{id}/duty-roster` for the log date (relievers marked "Reliever").
  Allocated guards missing from the roster are locked rows ("On leave until …", or "Not on duty this date" when no leave record
  is visible, e.g. for site managers): not submitted, not counted, no absence. For an existing log the saved rows are trimmed to
  the roster and new roster guards (relievers) are added for the unsaved shift. Rows reset when site or date changes; Save waits
  for the roster and existing-log check. Offboarding and site allocate/transfer/remove invalidate the leave, `duty-roster` and
  `site-guards` keys.

Checks: `node --test src/utils/leave.test.mjs`; browser: `python tests/leave_part2_browser.py` (same setup as below;
four guards per page: no leave, covered, uncovered, overdue; hr and zone_manager; output in `test-results/leave-part2/`).

### Guard allocation UI (2026-12-31)

`SiteDetail` (Guards tab) and `AllocationsPage`. "Today" and all date defaults use `localToday()` (`utils/localDate.js`, Africa/Dar_es_Salaam);
`hooks/useDebounce.js` delays searches by 300 ms.

- Below 640 px guard number, phone and start date move under the name and the actions stack. Guard rows show the start date, "Starts 5 Jan" for future allocations (`getSiteGuards(id, { include_upcoming: true })`, not for site
  managers) and "Last day …" for a scheduled removal (no actions). Upcoming rows offer Cancel instead of Remove. The deactivation warning counts only
  guards at the site today.
- Assign: the picker sends `start_date` and refetches when it changes; guards from the site's region and zone come first under a label, each with
  region and zone.
- Transfer: destinations come from `GET /sites` with server search and `status_filter=active` (50 at a time), without the current site or sites awaiting
  deactivation; the earliest date is the allocation's start. (The old list asked for `page_size=200`, which the API rejects with 422.)
- Remove: optional "Last day on site"; empty = today.
- Validation and server errors show inside the open dialog (`role="alert"`) and keep the selection.
- After a change `refreshAllocations` invalidates the site, the destination site, `available-guards`, `allocations`, `employees`, `employee`, `duty-roster`
  and `site-guards`, and **removes** their inactive cached copies: with `refetchOnMount: false`, invalidating alone leaves unopened pages stale.

Browser check against a live local backend (steps in the file): `python tests/allocations_browser.py` (zone manager at 375 px, admin at 1440 px).

## Bulk SMS UI (Part 2, 2026-12-16)

Files: `pages/SmsList.js`, `pages/SmsCompose.js`, `pages/SmsDetail.js`, `components/sms/SmsBits.jsx` (`SmsGate`, `TestModeBanner`,
status badges, `BalanceChip`, `useSmsSettings`, `formatDateTime`), `components/common/BackButton.jsx` (new shared back arrow: previous
in-app page, else the `to` fallback), `services/smsService.js`, `utils/sms.js`. Sidebar: **SMS** (`MessageSquare`) for full-access roles
and zone managers; site managers have their own menu without it. No new dependencies.

- The server is the authority for phones, rendering, counts and limits. The compose page never sends phones or rendered text; the
  live samples and the review both come from `POST /sms/preview`, debounced 600 ms. "Send…" stays disabled until the review matches
  the current inputs and nothing blocks (no valid recipients, over `max_recipients`, a message over `max_segments`, bad schedule).
- "Select all matching" sends `employee_filter` (type, zone, region, site, unallocated); the employee search box is **not** part of it.
  The checkbox list shows at most 500 rows (load more in steps of 100). With a site chosen the list comes from the site's current
  guards (`/employees` cannot filter by site), and the type/zone/region filters do not narrow that list (they still apply to
  "select all matching").
- Test mode: `TestModeBanner` shows when `GET /sms/settings` (or the preview) reports `dry_run`; the detail page also shows it for
  campaigns whose rows carry `dryrun-…` references.
- Schedule: `<input type="datetime-local">` in the browser's time zone, label from `Intl` (e.g. `Africa/Dar_es_Salaam (UTC+03:00)`),
  sent as an ISO instant. Scheduled sends need the server scheduler (KI-66).
- CSV: left-out recipients (compose) and all/failed messages (detail) are built in the browser with a UTF-8 BOM; cells starting with
  `= + - @` are prefixed with `'`.
- Not click-tested in a browser (KI-71). Fast checks: `node --test src/utils/sms.test.mjs`, `npm run build`.
