---
name: update-context
description: Refresh docs/PROJECT_CONTEXT.md, the standalone handoff file for a new AI session, from the current repo.
argument-hint: "[optional focus, e.g. 'roadmap only']"
disable-model-invocation: true
---
# Update project context: $ARGUMENTS

Refresh `docs/PROJECT_CONTEXT.md`. It is pasted into a new Claude or ChatGPT session that has **no access to the repo**, so it
must make sense on its own. Change only that file.

1. Read the current `docs/PROJECT_CONTEXT.md`, `CLAUDE.md`, `.claude/` (settings, hooks, rules, skills, agents), `docs/`
   (especially ROADMAP, KNOWN_ISSUES, DEPLOYMENT, DATA_MODEL, DOMAIN), and recent history: `git log --oneline -15`,
   `git status --short`, `git branch --show-current`, `git rev-list --left-right --count origin/<default>...<default>`.
2. Re-verify facts against code, not against other docs: Alembic head (`alembic heads` on the Docker test DB, with
   `DATABASE_URL` pointing at localhost), router/page/model lists (list the folders), library versions
   (`backend/requirements.txt`, `frontend/package.json`, Dockerfiles, CI), slash commands (list `.claude/skills/*/SKILL.md`),
   agents, hooks and rules. Re-run any command listed in section 8 that you are about to mark "verified" and note the date; mark
   the rest "not verified".
3. Update every section, keeping the 14-section structure: 1 How to use, 2 Snapshot, 3 Tech stack, 4 Repo structure,
   5 Architecture, 6 Data model, 7 Business rules and glossary, 8 Commands, 9 Claude Code workflow, 10 Current work,
   11 Roadmap, 12 Constraints, 13 How to write prompts, 14 Open questions. Refresh the front matter: `last_updated`
   (today), `snapshot_commit` (short hash and branch).
4. Rules:
   - Every claim comes from code, a command you ran, or existing docs. Mark inferred items "Unverified".
   - Use exact names and paths; summarise, do not paste large code blocks. Stay **under 500 lines**.
   - Never include secrets, keys, passwords, connection strings, real customer data, seeded credentials or URLs that give
     access. List environment variable **names** only.
   - Do not list exact security weaknesses. Refer to `docs/KNOWN_ISSUES.md` by KI id range instead.
   - Remove finished items from "Current work" and "Roadmap"; add new commands, skills, roles, modules and constraints.
5. Verify before finishing: every file path mentioned exists, `wc -l` is under 500, and a search for the words password,
   secret, token value, `postgresql://` with credentials, or `.env` contents finds nothing sensitive.
6. Report the file path, line count, what changed since the last version, and every item still marked "Unverified".
   Do not commit or push unless asked.
