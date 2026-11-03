---
name: release
description: Prepare a SecurityPro production release - verify, give the human the exact migration and deploy steps, and the rollback plan. Claude never deploys.
disable-model-invocation: true
---
# Release (prepare only)

Process evidence and gaps are in `docs/DEPLOYMENT.md` (partly Unverified). Claude does NOT run `gcloud`, the deploy scripts,
`git push`, or anything against production. The human runs the production steps.

1. Confirm the branch is `emergent` (default), the tree is clean, and run `/ship-check`. Stop on FAIL.
2. List migrations new since the last release (`git log` on `backend/alembic/versions/`) and confirm each is backward compatible.
3. Present the human with, in order:
   a. **Backup/restore point** in Neon before migrating (Unverified: confirm how the team does this).
   b. **Migration**, run by the human against production BEFORE deploying the backend:
      `cd backend && venv/Scripts/alembic.exe upgrade head` (uses `backend/.env`). Expected head: output of `alembic heads`.
   c. **Deploy** (one command, run by the human): `.\deploy.ps1` or `./deploy.sh`. It pushes `emergent` and runs the GitHub
      Actions pipeline (CI gate, Cloud Build, migration gate, smoke-tested release, auto-rollback). Add `-RunMigrations` /
      `--migrate` only when the release contains a migration (after the Neon restore point), `-Service frontend` for a
      frontend-only release. The pipeline deploys the image only and keeps the service's env vars (KI-40 fixed). It has never
      run yet (KI-48): suggest a frontend-only first run. See `docs/DEPLOYMENT.md`.
   d. **Smoke test**: `/api/health`, login, employee list, one contract view, one asset overview, as `admin` and `zone_manager`.
   e. **Rollback**: automatic if the live check fails; otherwise shift traffic back to the previous Cloud Run revision (name
      in the run summary) or revert and redeploy. The DB is not rolled back.
4. After the human confirms the release, update `docs/DEPLOYMENT.md` and `docs/DATABASE.md` (current head, applied note).
