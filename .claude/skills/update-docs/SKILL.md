---
name: update-docs
description: Bring SecurityPro docs back in line with recent code changes (docs/, CLAUDE.md, rules, skills).
argument-hint: "[git range, default: since docs last_updated]"
---
# Update docs

1. Find what changed: `git log --since=<oldest last_updated in docs/> --stat`, or the range in $ARGUMENTS. Include uncommitted changes.
2. Map changes to docs: routers/endpoints -> `docs/API.md`; models/migrations -> `docs/DATABASE.md` + `DATA_MODEL.md`
   (head id, migration table, counts); rules/status flows -> `BUSINESS_RULES.md` + `DOMAIN.md`; pages/services ->
   `FRONTEND.md`; modules/flows/integrations -> `ARCHITECTURE.md`/`CODEBASE.md`; deploy files -> `DEPLOYMENT.md`.
3. Verify against code, not against other docs. Re-run any command written in the docs that you touch. Mark what you could not
   verify as "Unverified".
4. Update `last_updated`, KNOWN_ISSUES (new/closed KI ids), ROADMAP, and CLAUDE.md/rules/skills if a command or convention changed.
5. Check every file path you mention exists. Keep docs short: delete what would not change how a future session behaves.
6. Do not fix bugs found along the way; log them.
