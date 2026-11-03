---
last_updated: 2026-11-03
status: derived from repo files and git history; nothing here was executed (no gcloud, no production access). "Unverified" marks inference.
---

# Deployment

## Environments
| Env | What | Notes |
|---|---|---|
| Local / test | Docker Postgres 16 on `:5433` (`docker-compose.test.yml`, tmpfs, disposable), backend `uvicorn` on :8000, Vite on :5173 | `DATABASE_URL` must be exported in every shell |
| Production | Google Cloud Run, project `elitagroup` (hard-coded in scripts), region `us-central1`; services `securitypro-backend` (port 8080, 1Gi) and `securitypro-frontend` (nginx, port 80, 512Mi); DB Neon Postgres; GCS bucket | **`backend/.env` points at the production DB** |

## Which deploy path is real (figured out from git history; Unverified by the owner)
- **Real (manual, from a developer machine):** `deploy.sh`, `deploy.ps1`, `quick-update.ps1` + `backend/cloudbuild.yaml`,
  `frontend/cloudbuild.yaml`, described in `DEPLOYMENT_GUIDE.md`. Newest history (May–June 2026), matches `backend/Dockerfile`
  (port 8080) and the Cloud Run names used in commit messages ("fx images on production").
- **Dead:** `.github/workflows/deploy.yml` (last touched 2026-04-30). It triggered on `main`, which is 19+ commits behind the
  default branch `emergent`, targeted different service names (`securitypro-api`/`securitypro-web`) and port 8000. It is now
  `workflow_dispatch` only so a push cannot deploy to the wrong services. Delete it once confirmed unused.
- `.github/workflows/ci.yml` (new, Unverified until it runs on GitHub) runs offline tests, migration chain and frontend build on PRs.
  Its steps were verified locally with the existing dev venv (single head, chain from scratch, downgrade/upgrade, 22 offline tests,
  `npm run build`). NOT verified: a clean `pip install -r requirements-prod.txt` (a fresh Python 3.13 venv did not finish
  resolving in ~8 minutes, so CI may be slow or need pinned versions; CI uses Python 3.11).

## Release steps (use `/release`; Claude prepares, the human executes)
1. On `emergent`, clean tree, `/ship-check` PASS. `deploy.sh` tags images with the git short SHA, so commit first.
2. **Migrations first, by the human**, against production: `cd backend && venv/Scripts/alembic.exe upgrade head`
   (reads `backend/.env`). The deploy scripts and the app image **do not run migrations** (KI-39). Take a Neon restore
   point/branch beforehand (Unverified: confirm the team's backup method).
3. Deploy: `./deploy.sh` or `.\quick-update.ps1` with `DATABASE_URL`, `JWT_SECRET_KEY`, `GCS_BUCKET_NAME`, `GCS_PROJECT_ID` set in the
   shell. Backend first, then frontend built with `VITE_API_URL` = backend URL.
4. Smoke test: `GET /api/health`, login, employee list/detail, a contract, asset overview, one `zone_manager` view.

## Rollback
- Redeploy/shift traffic to the previous Cloud Run revision (or previous image tag) for backend and frontend:
  `gcloud run services update-traffic <service> --region us-central1 --project elitagroup --to-revisions=<rev>=100` (Unverified).
  `DEPLOYMENT_GUIDE.md` documents redeploying an older image tag (`gcr.io/<project>/securitypro-backend:<tag>`).
- The database is **not** rolled back. Therefore every migration must be backward compatible with the previous release
  (see [DATA_MODEL.md](DATA_MODEL.md)). Data restore = Neon restore (Unverified).

## Environment variable names (values never in repo)
- Backend: `DATABASE_URL`, `JWT_SECRET_KEY`, `CORS_ORIGINS`, `GCS_BUCKET_NAME`, `GOOGLE_APPLICATION_CREDENTIALS`
  (Cloud Run secret `gcs-key`), `MEDIA_CDN_BASE_URL` (optional; `CDN_BASE_URL` also read), `PORT` (Cloud Run), `GCS_PROJECT_ID`
  (passed by scripts, not read by code).
- Frontend (build-time): `VITE_API_URL`.
- Tests: `REACT_APP_BACKEND_URL`, `DAILY_LOGS_DB_TEST`.
- GitHub secrets referenced by the dormant workflow: `GCP_PROJECT_ID`, `GCP_SA_KEY`, `GCP_RUN_SA_EMAIL`, `DATABASE_URL`,
  `SECRET_KEY`, `GCS_BUCKET_NAME`, `VITE_API_URL`.

## Known deployment risks
- KI-39 no migration step in scripts. KI-40 `--set-env-vars` replaces all env vars and omits `CORS_ORIGINS`/`MEDIA_CDN_BASE_URL`,
  so CORS falls back to `*` unless set elsewhere (Unverified what is currently set on the service).
- KI-42 root `docker-compose.yml` loads `backend/.env` (production). Use `docker-compose.test.yml`.
- Every cold start runs seed + contract expiry across all orgs (KI-25, KI-36). Python/Node differ: Docker uses Python 3.11 /
  Node 18, local machine has 3.13 / 25 (KI-44).
