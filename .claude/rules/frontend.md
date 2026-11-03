---
paths:
  - "frontend/**"
---
# Frontend rules

- Stack: React 19, Vite 6, React Query 5, shadcn/ui in `src/components/ui/` (generated, avoid hand edits), sonner toasts.
  `.js` files contain JSX; `@/` = `src/`.
- All API calls go through `@/lib/api` and a `src/services/*Service.js` file. No direct axios, no trailing slashes.
- React Query: global `staleTime` 5 min and `refetchOnMount: false`, so every mutation must invalidate every affected
  key prefix (e.g. employee edits touch `['employees']`, `['employee', id]`, kit/assets keys).
- v5 API: use `placeholderData: (prev) => prev`, not `keepPreviousData`.
- List filters live in the URL via `useFilterState` (string values only; reset `page` when a filter changes).
- Role gating in the UI is cosmetic: the backend is the authority. Use `constants/userRoles.js` sets and `useZoneScope()`;
  do not invent new role sets.
- Dates: `new Date().toISOString()` is UTC (KI-19); Tanzania is UTC+3.
- Check = `cd frontend && npm run build` (no lint, no tests). Click through the changed flow as `admin` and `zone_manager`
  against a backend running on the Docker DB, and check the browser console.
- New page: route in `App.js`, nav entry in `components/layout/Sidebar.js`, entry in `docs/FRONTEND.md`.
