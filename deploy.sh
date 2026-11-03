#!/bin/bash
# SecurityPro: ONE-COMMAND DEPLOY (bash twin of deploy.ps1).
#
# Pushes your commits to GitHub and starts the "Deploy to Cloud Run" pipeline (.github/workflows/deploy.yml), then
# follows it to the end. The pipeline does the real work (CI gate, build, migration gate, smoke-tested release,
# automatic rollback). This script never calls gcloud and needs no production secrets on your machine.
#
#   ./deploy.sh                     # release frontend + backend
#   ./deploy.sh --service frontend  # frontend only (both | frontend | backend)
#   ./deploy.sh --migrate           # also run `alembic upgrade head` on production (take a Neon restore point first)
#   ./deploy.sh --yes               # no confirmation prompts
#   ./deploy.sh --no-watch          # start the pipeline and return
#
# Docs: docs/DEPLOYMENT.md
set -euo pipefail
cd "$(dirname "$0")"

BRANCH=emergent
WORKFLOW=deploy.yml
SERVICE=both
MIGRATE=false
YES=false
WATCH=true

while [ $# -gt 0 ]; do
  case "$1" in
    --service) SERVICE="${2:-}"; shift 2 ;;
    --migrate) MIGRATE=true; shift ;;
    --yes) YES=true; shift ;;
    --no-watch) WATCH=false; shift ;;
    *) echo "Unknown option: $1"; exit 1 ;;
  esac
done
case "$SERVICE" in both|frontend|backend) ;; *) echo "x --service must be both, frontend or backend"; exit 1 ;; esac

fail() { echo "x $*" >&2; exit 1; }

command -v gh >/dev/null || fail "GitHub CLI (gh) is not installed (https://cli.github.com)"
gh auth status >/dev/null 2>&1 || fail "gh is not logged in (run: gh auth login)"
[ "$(git rev-parse --abbrev-ref HEAD)" = "$BRANCH" ] || fail "Deploys run from '$BRANCH' (you are on '$(git rev-parse --abbrev-ref HEAD)')"
[ -z "$(git status --porcelain --untracked-files=no)" ] || fail "Uncommitted changes to tracked files: commit or stash them first"

git fetch origin "$BRANCH" --quiet
BEHIND=$(git rev-list --count "HEAD..origin/$BRANCH")
AHEAD=$(git rev-list --count "origin/$BRANCH..HEAD")
[ "$BEHIND" -eq 0 ] || fail "Your branch is $BEHIND commit(s) behind origin/$BRANCH. Run: git pull --ff-only"

SHA=$(git rev-parse --short HEAD)
echo
echo "Release : $SHA on $BRANCH"
echo "Service : $SERVICE"
echo "Migrate : $MIGRATE"
if [ "$AHEAD" -gt 0 ]; then
  echo "Unpushed commits that will be pushed:"
  git log --oneline "origin/$BRANCH..HEAD"
fi
[ "$MIGRATE" = false ] || echo "Migrations will change the PRODUCTION database. Have you taken a Neon restore point?"

if [ "$YES" = false ]; then
  read -r -p "Deploy to PRODUCTION (Cloud Run, project elitagroup)? [y/N] " ANSWER
  case "$ANSWER" in y|Y|yes|YES) ;; *) echo "Cancelled."; exit 1 ;; esac
fi

[ "$AHEAD" -eq 0 ] || git push origin "$BRANCH"

gh workflow run "$WORKFLOW" --ref "$BRANCH" -f "service=$SERVICE" -f "run_migrations=$MIGRATE"

FULL_SHA=$(git rev-parse HEAD)
RUN_ID=""
for _ in $(seq 1 12); do
  sleep 5
  RUN_ID=$(gh run list --workflow "$WORKFLOW" --branch "$BRANCH" --event workflow_dispatch --limit 5 \
    --json databaseId,headSha --jq ".[] | select(.headSha==\"$FULL_SHA\") | .databaseId" | head -n1)
  [ -z "$RUN_ID" ] || break
done
[ -n "$RUN_ID" ] || fail "Workflow started but its run was not found. Check the Actions tab on GitHub."

URL=$(gh run view "$RUN_ID" --json url --jq '.url')
echo "Pipeline started: $URL"
echo "If the production environment has required reviewers, approve the run on GitHub."
[ "$WATCH" = true ] || exit 0

if gh run watch "$RUN_ID" --exit-status; then
  echo "Deploy complete: $SHA is live."
else
  fail "Deploy FAILED. Open $URL for the logs. A failed live check rolls traffic back automatically; the database is never rolled back."
fi
