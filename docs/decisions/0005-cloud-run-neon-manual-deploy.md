# 0005 Cloud Run + Neon, manual script deploys
Status: accepted; deploy path inferred from git history (Unverified by owner)

**Context.** A GitHub Actions workflow (Cloud Run job for migrations) was written first (2026-04-30), then replaced in
practice by local scripts (2026-05-06: `deploy.sh`, `deploy.ps1`, `quick-update.ps1`, Cloud Build configs).

**Decision.** Build with Cloud Build, deploy two Cloud Run services from a developer machine. Migrations are run manually by
the human against production before the backend deploy. Rollback = previous Cloud Run revision/image.

**Consequences.** No automated migration or test gate before release (KI-39); env vars are overwritten on each deploy (KI-40).
Migrations must therefore be backward compatible (`docs/DATA_MODEL.md`). `deploy.yml` kept only as manual `workflow_dispatch`.
