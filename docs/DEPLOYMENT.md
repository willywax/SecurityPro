---
last_updated: 2026-12-31
status: direct GCP release verified 2026-11-04; GitHub pipeline still unconfigured/unverified. "Unverified" marks inference.
---

# Deployment

## TL;DR
```
.\deploy.ps1                       # Windows: push + release frontend and backend
.\deploy.ps1 -Service frontend     # frontend only
.\deploy.ps1 -RunMigrations        # also apply Alembic migrations to production first (take a Neon restore point!)
./deploy.sh [--service frontend] [--migrate]      # bash equivalent
```
One command pushes your commits to GitHub and starts the **Deploy to Cloud Run** GitHub Actions pipeline, then follows it
until it finishes. Everything that touches GCP happens inside the pipeline; your machine never needs `gcloud` or production
secrets for a release. Claude never runs these (CLAUDE.md): the human does.

## Environments
| Env | What | Notes |
|---|---|---|
| Local / test | Docker Postgres 16 on `:5433` (`docker-compose.test.yml`, tmpfs, disposable), backend `uvicorn` on :8000, Vite on :5173 | `DATABASE_URL` must be exported in every shell |
| CI | GitHub Actions, throwaway Postgres service container | `ci.yml`, never touches production |
| Production | Google Cloud Run, project `elitagroup`, region `us-central1`; services `securitypro-backend` (port 8080, 1Gi) and `securitypro-frontend` (nginx, port 80, 512Mi); DB Neon Postgres; GCS bucket | **`backend/.env` points at the production DB** |

## The pipeline (`.github/workflows/deploy.yml`)
Trigger: manual (`workflow_dispatch`) from `deploy.ps1` / `deploy.sh` or the GitHub Actions UI. Inputs: `service`
(`both` | `frontend` | `backend`) and `run_migrations` (boolean, default false). Only runs from branch `emergent`; one deploy at a
time (`concurrency: deploy-production`).

```
guard ──► ci (ci.yml as a reusable workflow) ──► backend ──► frontend
```
| Stage | What it does |
|---|---|
| `guard` | Fails unless the ref is `emergent`. Image tag = git short SHA (7 chars), so every image maps to a commit. |
| `ci` | Re-runs `ci.yml`: single Alembic head, migration chain from scratch, downgrade/upgrade, 5 offline test files, `npm run build`. A failure stops the release. |
| `backend` | (job uses the `production` environment) authenticate to GCP with Workload Identity Federation, build the image with Cloud Build from a **clean checkout** (`backend/cloudbuild.yaml` → `gcr.io/elitagroup/securitypro-backend:<sha>`), **migration gate**, then release the revision (below). |
| `frontend` | Runs after the backend (or alone). Reads the live backend URL, builds with `_VITE_API_URL=<backend url>` (`frontend/cloudbuild.yaml` → `gcr.io/elitagroup/securitypro-frontend:<sha>`), then releases the revision. Skipped if the backend job failed. |

### Migration gate (backend job)
The pipeline pulls the freshly built image and runs `python -m alembic current` against production (`DATABASE_URL`
secret, never printed):
- database at head → continue;
- not at head and `run_migrations` **false** → the run **fails before anything is deployed** (this closes KI-39: code can no
  longer ship ahead of its schema);
- not at head and `run_migrations` **true** → `alembic upgrade head`, re-check, then deploy.

Migrations must stay backward compatible: rollback restores the old image against the new schema (DATA_MODEL.md). The
database is **never** rolled back by the pipeline.

### Release a revision (`.github/actions/cloudrun-release`)
Used by both services:
1. Records the revision currently serving 100% of traffic (the rollback target).
2. `gcloud run deploy --image <sha image> --no-traffic --tag candidate`. **Only the image changes**: env vars, secrets
   (`gcs-key`), memory/CPU/scaling and CORS settings stay as configured on the service (this closes KI-40; it also means the
   workflow cannot set env vars. Change those on the service itself).
3. Smoke-tests the candidate URL with no user traffic: backend `GET /api/health` must contain `healthy`; frontend `GET /`
   must contain `id="root"`.
4. Promotes the candidate to 100% traffic, then smoke-tests the live URL.
5. If the live check fails, traffic goes back to the recorded previous revision automatically and the run fails.
6. Removes the `candidate` tag. A summary (image, URL, rollback revision) is written to the run page.

If a service does not exist yet, the run fails with a clear message: creating a service is a one-time manual bootstrap.

## One-time setup (human, once) — all Unverified
The old `GCP_SA_KEY` JSON key is **not** used; the pipeline uses Workload Identity Federation (no long-lived key in GitHub).

1. **GCP** (needs project-admin; replace `OWNER/REPO` with the GitHub repository):
   ```bash
   PROJECT_ID=elitagroup
   PROJECT_NUMBER=$(gcloud projects describe $PROJECT_ID --format='value(projectNumber)')
   gcloud iam service-accounts create github-deployer --project $PROJECT_ID
   SA=github-deployer@$PROJECT_ID.iam.gserviceaccount.com
   gcloud iam workload-identity-pools create github --location=global --project $PROJECT_ID
   gcloud iam workload-identity-pools providers create-oidc github-oidc --location=global --project $PROJECT_ID \
     --workload-identity-pool=github --issuer-uri=https://token.actions.githubusercontent.com \
     --attribute-mapping="google.subject=assertion.sub,attribute.repository=assertion.repository" \
     --attribute-condition="assertion.repository=='OWNER/REPO'"
   gcloud iam service-accounts add-iam-policy-binding $SA --project $PROJECT_ID --role roles/iam.workloadIdentityUser \
     --member "principalSet://iam.googleapis.com/projects/$PROJECT_NUMBER/locations/global/workloadIdentityPools/github/attribute.repository/OWNER/REPO"
   # Roles the deployer needs (Unverified: trim or extend after the first run):
   for ROLE in roles/run.admin roles/cloudbuild.builds.editor roles/storage.admin roles/logging.viewer roles/serviceusage.serviceUsageConsumer; do
     gcloud projects add-iam-policy-binding $PROJECT_ID --member serviceAccount:$SA --role $ROLE
   done
   # Allow it to deploy services that run as their runtime service account:
   gcloud iam service-accounts add-iam-policy-binding <RUNTIME_SA_EMAIL> --member serviceAccount:$SA --role roles/iam.serviceAccountUser
   ```
   Print the provider resource name for step 2:
   `projects/$PROJECT_NUMBER/locations/global/workloadIdentityPools/github/providers/github-oidc`.
2. **GitHub repository secrets** (Settings → Secrets and variables → Actions):
   | Secret | Value |
   |---|---|
   | `GCP_WORKLOAD_IDENTITY_PROVIDER` | the provider resource name above |
   | `GCP_DEPLOY_SERVICE_ACCOUNT` | `github-deployer@elitagroup.iam.gserviceaccount.com` |
3. **GitHub environment `production`** (Settings → Environments): add **required reviewers** (this is the approval gate:
   both deploy jobs wait for it) and restrict deployment branches to `emergent`. Add the environment secret
   `DATABASE_URL` = the production Neon URL (same value the backend service uses; used only by the migration gate).
4. **Local machine**: install the GitHub CLI and run `gh auth login`. Check everything with `.\validate-deployment.ps1`
   (read-only; lists missing secrets by name, never reads `backend/.env` or key files).
5. Optional hardening: protect `emergent` (require the CI check) so a release cannot come from unreviewed code.

## Release steps (normal day)
1. Work on `emergent`, run `/ship-check` (Claude) until PASS, commit.
2. **Only if the release contains a new migration:** take a Neon restore point/branch first (Unverified: confirm the team's
   backup method), then deploy with `-RunMigrations` / `--migrate`.
3. `.\deploy.ps1` (or `./deploy.sh`). It checks the tree is clean and on `emergent`, shows the commits it will push, asks for
   confirmation, pushes, starts the pipeline and streams its status. Approve the run on GitHub if reviewers are required.
4. Smoke test by hand after it reports success: login, employee list/detail, a contract, asset overview, one `zone_manager`
   view. The pipeline only checks `/api/health` and that the SPA shell loads.
5. If `-RunMigrations` was used, update `docs/DATABASE.md` (current head, applied note).

Useful: `.\check-status.ps1` (needs `gcloud`) shows the live revisions; the run page (link printed by `deploy`) shows logs.

## Rollback
- **Automatic:** a failed live smoke test returns traffic to the previous revision (see above). A failed candidate test never
  receives traffic.
- **Manual (code):** redeploy an older commit (`git revert` then `.\deploy.ps1`), or shift traffic in Cloud Run to the previous
  revision: `gcloud run services update-traffic <service> --region us-central1 --project elitagroup --to-revisions=<rev>=100`
  (the previous revision name is in the run summary). Images stay at `gcr.io/elitagroup/securitypro-<service>:<sha>`.
- **Database:** never rolled back. This is why migrations must be backward compatible. Data restore = Neon restore (Unverified).

## Break-glass (pipeline unavailable)
`DEPLOYMENT_GUIDE.md` documents the old manual `gcloud` commands. If you use them, do **not** pass `--set-env-vars` (it replaces
every env var on the service, KI-40), run migrations yourself first, and build from a clean checkout.
`quick-update.ps1` now just forwards to `deploy.ps1`.

## Files
| File | Role |
|---|---|
| `.github/workflows/deploy.yml` | the pipeline |
| `.github/actions/cloudrun-release/action.yml` | deploy-no-traffic → smoke → promote → smoke → auto-rollback |
| `.github/workflows/ci.yml` | checks; also the release gate (`workflow_call`) |
| `deploy.ps1` / `deploy.sh` | the one-command trigger (checks, push, start, watch) |
| `validate-deployment.ps1` | read-only preflight, also run by `deploy.ps1` |
| `.gcloudignore` | excludes `.env`, keys, `node_modules`, `venv`, docs, tests from `gcloud builds submit` uploads |
| `backend/cloudbuild.yaml`, `frontend/cloudbuild.yaml` | image builds (unchanged) |
| `check-status.ps1` | read-only status via `gcloud` (unchanged) |

## Environment variable names (values never in repo)
- Backend (set **on the Cloud Run service**, preserved by the pipeline): `DATABASE_URL`, `JWT_SECRET_KEY`, `CORS_ORIGINS`,
  `GCS_BUCKET_NAME`, `GOOGLE_APPLICATION_CREDENTIALS` (Cloud Run secret `gcs-key`), `MEDIA_CDN_BASE_URL` (optional;
  `CDN_BASE_URL` also read), `PORT` (Cloud Run), `GCS_PROJECT_ID`.
- Bulk SMS (set on the Cloud Run service; never in the repo, DB or logs; template in `backend/.env.example`):
  `BEEM_API_KEY`, `BEEM_SECRET_KEY`, `BEEM_SENDER_ID` (registered, active Beem sender ID, ≤11 chars),
  `SMS_DRY_RUN` (**dry-run unless exactly `false`**: leaving it unset sends nothing), `SMS_MAX_RECIPIENTS` (default 1000),
  `SMS_DISPATCH_TOKEN` (long random secret for Cloud Scheduler; unset = `POST /api/sms/dispatch` answers 503).
- Frontend (build-time): `VITE_API_URL` (the pipeline passes the live backend URL).
- Tests: `REACT_APP_BACKEND_URL`, `DAILY_LOGS_DB_TEST`.
- GitHub: secrets `GCP_WORKLOAD_IDENTITY_PROVIDER`, `GCP_DEPLOY_SERVICE_ACCOUNT` (repository) and `DATABASE_URL`
  (`production` environment).

## Known deployment risks
- **The pipeline has never run.** Expect first-run fixes (IAM roles, Cloud Build permissions, `docker pull` from `gcr.io`,
  the `python -m alembic` entry inside the image). Run `-Service frontend` first: it has no database step.
- The migration gate connects to the production database from a GitHub runner, so Neon must accept connections from the
  internet (it normally does). `DATABASE_URL` is stored in GitHub; rotate it with the service when it changes.
- Cold starts run seed + contract expiry across all orgs (KI-25, KI-36) and the candidate revision does that too.
  Python/Node differ between Docker and local (KI-44).
- `gcr.io` is served by Artifact Registry; the image names were kept so rollback by tag keeps working. Migrating to Artifact
  Registry naming is a separate change.
- KI-42 root `docker-compose.yml` loads `backend/.env` (production). Use `docker-compose.test.yml`.
- A traffic rollback does not undo migrations or data written by the failed release.

## Verified release — 2026-11-04 (Africa/Nairobi)

- User-authorized direct GCP fallback deployed source commit `20c94f6` (including the employee list response-envelope fix) to project `elitagroup`, region `us-central1`.
- GitHub deployment could not be used: the Workload Identity repository secrets and `production` environment were absent. No IAM/pipeline setup was changed.
- Clean source archive explicitly included application directories and excluded local environments, credentials, uploads and the legacy backup script.
- Images: `gcr.io/elitagroup/securitypro-backend:release-20c94f6-20261104` and `gcr.io/elitagroup/securitypro-frontend:release-20c94f6-20261104`.
- Cloud Build: backend `0e9487fa-792e-445e-9d3a-f03fb71c65c7`; frontend `b9df5102-713a-4623-9f5a-f32fe2a8049c`; both succeeded.
- Live revisions: `securitypro-backend-r20c94f6-1104`, `securitypro-frontend-r20c94f6-1104`, each receiving 100% traffic after candidate checks. Existing runtime environment, secrets and service settings were preserved.
- Rollback revisions: `securitypro-backend-r70a9d7e-0929`, `securitypro-frontend-r70a9d7e-0929`.
- Production was already at Alembic head `b8d2f0a4c6e1`; no migration was executed during this release.
- Pre-release PostgreSQL 17 custom-format backup streamed directly to private GCS: `gs://elitagroup-securitypro-backups/releases/20261104-20c94f6/pre-release.dump` (3,560,946 bytes). Uniform bucket access and public access prevention enabled. `pg_restore --list` verified the archive; no local dump or secret file was written.
- Validation: backend regression suite 24 passed / 1 skipped; two frontend response-envelope tests passed; cloud frontend/backend builds passed. Local browser exercised admin site assignment, site-manager navigation, staff/site read-only controls, log/event creation and restricted route redirect without JS errors or API failures. Production checks verified health, new OpenAPI routes and role, frontend bundle/API URL and login page render. No production user-data mutations were used for smoke tests.

## Bulk SMS: Cloud Run and scheduling (2026-12-16, Unverified)

- **CPU allocation:** no file in the repo sets `--no-cpu-throttling` or `--min-instances`, and the pipeline preserves the service's
  settings, so the backend is presumed to run with the Cloud Run default (CPU only while a request is in flight; KI-65). The SMS module
  therefore never works after a response: sending happens inside requests with a ~20 s budget, from a queue in the database.
  To check: `gcloud run services describe securitypro-backend --region us-central1 --project elitagroup --format="value(spec.template.metadata.annotations)"`
  and look for `run.googleapis.com/cpu-throttling`.
- **Enable live sending** (human, once): set the Beem variables above on the service (Console → Edit & deploy new revision → Variables,
  or `gcloud run services update --update-env-vars`, never `--set-env-vars`, KI-40), keep `SMS_DRY_RUN` unset until a test send to a
  staff phone has been checked, then set `SMS_DRY_RUN=false`.
- **Scheduled sends** need Cloud Scheduler (not set up, KI-66). Example (human, Unverified):
  ```bash
  gcloud scheduler jobs create http securitypro-sms-dispatch --project elitagroup --location us-central1 \
    --schedule "* * * * *" --http-method POST \
    --uri "https://<backend-url>/api/sms/dispatch" \
    --headers "X-Dispatch-Token=<same value as SMS_DISPATCH_TOKEN>"
  ```
  Each call processes due campaigns for ~20 s and returns `{due, processed}`. Without it, scheduled campaigns only go out when someone
  calls `POST /api/sms/campaigns/{id}/process`.

## Verified release — 2026-12-17 (Africa/Nairobi)

- Deployed source commit `2978b58` to both Cloud Run services in `elitagroup`, `us-central1`, using clean source archives and preserving runtime configuration.
- GitHub Actions could not start jobs because the account was locked due to billing; deployment secrets also remained absent. Used the documented direct GCP fallback.
- Cloud Build succeeded: backend `0b54a99a-4ee0-4cad-a3a2-9ba08e2c12a6`, frontend `d254f9c2-7ccf-440e-88b6-14cd8ef0b013`. Images use tag `2978b58`.
- Verified private PostgreSQL backup before migrations: `gs://elitagroup-securitypro-backups/releases/20261217-2978b58/pre-release.dump` (5,086,791 bytes; archive inspected with `pg_restore --list`).
- Applied guard leave and SMS migrations from `d5b8e1f3a7c4` to `e7a2c4f6b8d0`; production confirmed at head. An initial connection failure occurred before migration execution; retry succeeded.
- Revisions: `securitypro-backend-r2978b58-1217`, `securitypro-frontend-r2978b58-1217`. Candidate and live smoke checks passed; both promoted to 100% traffic.
- Rollback revisions: backend `securitypro-backend-r2eadbeb-1106`, frontend `securitypro-frontend-r6c65a0a-1204`.
- Validation: full migration chain and latest downgrade/re-upgrade passed on disposable PostgreSQL 17; 214 backend tests passed and 1 skipped across the initial run and targeted rerun after installing the missing local `aiosqlite` test dependency; 23 frontend tests passed. Live OpenAPI includes leave and SMS routes. Authenticated user workflows and live SMS delivery were not exercised.


## SMS settings release — 2026-12-17 (Africa/Nairobi)

- Deployed application source `5a63808` to both Cloud Run services using isolated source archives; unrelated local leave changes were excluded. PostgreSQL regression updates are committed separately as `2e42d6b`.
- Cloud Build succeeded: backend `d1a6f12f-7e73-45c5-b8cb-c5e4400d88c8`, frontend `95acbfa0-78ab-4fa8-9864-531bfc32e85e`. Both images use tag `5a63808`.
- Verified private backup: `gs://elitagroup-securitypro-backups/releases/20261217-5a63808/pre-release.dump` (5,148,531 bytes). After upload, streaming archive verification stalled; a separate in-memory download and `pg_restore --list` check succeeded before migration. No local dump file was created.
- Applied production migration `e7a2c4f6b8d0` → `e8b3d5f7a9c1`; confirmed at head. Runtime credential encryption is available through the existing configured server secret.
- Both `securitypro-backend-r5a63808-1217` and `securitypro-frontend-r5a63808-1217` passed candidate and live checks and receive 100% traffic. Candidate tags removed. Runtime environment, secrets and scaling settings preserved.
- Rollback revisions: `securitypro-backend-r2978b58-1217` and `securitypro-frontend-r2978b58-1217`. The migration is additive; code rollback does not require schema rollback.
- Validation: full local migration chain plus latest downgrade/re-upgrade; 63 SMS tests including PostgreSQL HTTP flow; 10 frontend tests; both cloud builds; live health, settings PUT OpenAPI schema, frontend `/settings` shell and settings bundle/API URL. No real SMS was sent and production credentials were not changed.
- Administrators/directors can now manage Beem API key, secret key, sender ID, enabled state and test mode in Settings. See `SMS_SETTINGS.md`; saved credentials override environment defaults per organization.

## Verified release — 2026-12-31 (Africa/Nairobi)

- Deployed application commit `570a4e1` from `emergent` to both Cloud Run services in `elitagroup`, `us-central1`. Clean source archives excluded local environments, credentials and the legacy backup script; existing runtime configuration was preserved.
- GitHub Actions jobs could not start because the account was locked for billing; deployment secrets remained absent. Used the documented direct GCP fallback.
- Cloud Build succeeded: backend `6fdd0555-aa48-4c5d-95b5-906b21c3a40d`, frontend `aa2ca2c7-680c-4d4c-b612-d5de9bec476d`. Both images use tag `570a4e1`.
- Verified private backup: `gs://elitagroup-securitypro-backups/releases/20261231-570a4e1/pre-release.dump` (5,417,994 bytes; downloaded and checked with `pg_restore --list`). The first streaming attempt timed out before migration; retry used container tmpfs and succeeded. No local dump or credential file was created.
- Production duplicate-active-allocation preflight found zero conflicts. Applied `e8b3d5f7a9c1` → `f3a6c8e1b5d9` and confirmed the database at head.
- Live revisions: `securitypro-backend-r570a4e1-1231` and `securitypro-frontend-r570a4e1-1231`, each promoted to 100% after candidate checks; live checks passed and candidate tags were removed.
- Rollback revisions: `securitypro-backend-r5a63808-1217` and `securitypro-frontend-r5a63808-1217`. Code rollback does not roll back the database.
- Validation: full disposable PostgreSQL migration chain and latest downgrade/re-upgrade; 232 backend tests passed, 1 skipped; 29 frontend tests passed; frontend production build passed. Local allocation browser checks passed for desktop admin and mobile zone manager; leave browser checks passed for HR and zone manager across employee list/detail, offboarding, site guards, picker and daily logs. Production health, OpenAPI and SPA shell checks passed. Authenticated production workflows were not exercised.
