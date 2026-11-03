---
paths:
  - "backend/tests/**"
  - "backend_test.py"
  - ".github/workflows/**"
---
# Test rules

- Run pytest only with `DATABASE_URL` set to localhost (hook-enforced); production sits behind `backend/.env`.
- Offline (no server, no DB): `test_daily_logs_two_shift.py`, `test_daily_logs_list.py`, `test_issuance_filters.py`.
  `test_employee_asset_report.py` needs `httpx`, which is not in `requirements.txt` (KI-43).
- The other files call a live server through `REACT_APP_BACKEND_URL` and need pre-existing employees/clients/contracts.
  If you run them, start uvicorn on the Docker DB on port 8001 and stop it afterwards. `test_assets.py` targets a dead
  router: ignore it.
- New business-logic tests should be offline where possible (pure functions, query builders) so CI can run them.
- Tests must never print or require real credentials or customer data. Use the seed admin on the Docker DB only.
- When a test is added, removed or fixed, update the commands in `CLAUDE.md` and `.github/workflows/ci.yml`.
