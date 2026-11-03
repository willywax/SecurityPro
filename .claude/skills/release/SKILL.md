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
   c. **Deploy**: `./deploy.sh` (tag = git short SHA, needs a committed HEAD) or `.\quick-update.ps1` (timestamp tag). Both read
      `DATABASE_URL`, `JWT_SECRET_KEY`, `GCS_BUCKET_NAME`, `GCS_PROJECT_ID` from the shell and use `--set-env-vars`, which
      REPLACES all env vars on the service (KI-40): check nothing else (e.g. `CORS_ORIGINS`, `MEDIA_CDN_BASE_URL`) is lost.
   d. **Smoke test**: `/api/health`, login, employee list, one contract view, one asset overview, as `admin` and `zone_manager`.
   e. **Rollback**: shift traffic back to the previous Cloud Run revision of `securitypro-backend` / `securitypro-frontend`
      (`gcloud run services update-traffic ... --to-revisions=<previous>=100`, Unverified). The DB is not rolled back.
4. After the human confirms the release, update `docs/DEPLOYMENT.md` and `docs/DATABASE.md` (current head, applied note).
