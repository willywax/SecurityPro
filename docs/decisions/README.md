# Decision records

Short records of decisions evident from code or git history. Add a new numbered file when a significant decision is made;
never rewrite history, supersede instead. Format: Context, Decision, Consequences, Status. "Unverified" = inferred.

| # | Decision |
|---|---|
| [0001](0001-postgres-replaces-mongo.md) | PostgreSQL + SQLAlchemy async replaced MongoDB |
| [0002](0002-tenancy-by-org-id-column.md) | Multi-tenancy by `org_id` column, no RLS |
| [0003](0003-inline-roles-and-zone-scoping.md) | Inline role checks; zone scoping via helper |
| [0004](0004-files-as-gcs-paths.md) | Store GCS object paths, sign on read |
| [0005](0005-cloud-run-neon-manual-deploy.md) | Cloud Run + Neon, manual script deploys |
| [0006](0006-string-status-columns.md) | Prefer string status columns over native enums |
| [0007](0007-docker-test-db-and-prod-guard.md) | Disposable Docker DB for dev/tests; production guarded by hook |
