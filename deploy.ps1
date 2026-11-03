# SecurityPro: ONE-COMMAND DEPLOY.
#
# Pushes your commits to GitHub and starts the "Deploy to Cloud Run" pipeline (.github/workflows/deploy.yml), then
# follows it to the end. The pipeline does the real work (CI gate, build, migration gate, smoke-tested release,
# automatic rollback). This script never calls gcloud and needs no production secrets on your machine.
#
#   .\deploy.ps1                      # release frontend + backend
#   .\deploy.ps1 -Service frontend    # frontend only
#   .\deploy.ps1 -RunMigrations       # also run `alembic upgrade head` on production (take a Neon restore point first)
#   .\deploy.ps1 -Yes                 # no confirmation prompts
#   .\deploy.ps1 -NoWatch             # start the pipeline and return
#
# Docs: docs/DEPLOYMENT.md

param(
    [ValidateSet('both', 'frontend', 'backend')][string]$Service = 'both',
    [switch]$RunMigrations,
    [switch]$Yes,
    [switch]$NoWatch
)

$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$Branch = 'emergent'
$Workflow = 'deploy.yml'

function Fail($message) { Write-Host "x $message" -ForegroundColor Red; exit 1 }
function Confirm-Step($question) {
    if ($Yes) { return }
    $answer = Read-Host "$question [y/N]"
    if ($answer -notmatch '^(y|yes)$') { Write-Host 'Cancelled.'; exit 1 }
}

# 1. Preflight (read-only): gh installed + logged in, secrets present, branch, clean tree.
& "$PSScriptRoot\validate-deployment.ps1"
if ($LASTEXITCODE -ne 0) { Fail 'Preflight failed. Fix the items above, then run deploy again.' }

# 2. Is everything pushed? Push your commits (never force).
git fetch origin $Branch --quiet
if ($LASTEXITCODE -ne 0) { Fail 'git fetch failed.' }
$behind = [int](git rev-list --count "HEAD..origin/$Branch")
$ahead = [int](git rev-list --count "origin/$Branch..HEAD")
if ($behind -gt 0) { Fail "Your branch is $behind commit(s) behind origin/$Branch. Run 'git pull --ff-only' first." }

$sha = (git rev-parse --short HEAD).Trim()
Write-Host ''
Write-Host "Release  : $sha on $Branch" -ForegroundColor Cyan
Write-Host "Service  : $Service" -ForegroundColor Cyan
Write-Host "Migrate  : $($RunMigrations.IsPresent)" -ForegroundColor Cyan
if ($ahead -gt 0) {
    Write-Host "Unpushed commits that will be pushed:" -ForegroundColor Yellow
    git log --oneline "origin/$Branch..HEAD"
}
if ($RunMigrations) {
    Write-Host 'Migrations will change the PRODUCTION database. Have you taken a Neon restore point?' -ForegroundColor Yellow
}
Confirm-Step 'Deploy to PRODUCTION (Cloud Run, project elitagroup)?'

if ($ahead -gt 0) {
    git push origin $Branch
    if ($LASTEXITCODE -ne 0) { Fail 'git push failed.' }
}

# 3. Start the pipeline for exactly this commit.
$migrate = $RunMigrations.IsPresent.ToString().ToLower()
gh workflow run $Workflow --ref $Branch -f "service=$Service" -f "run_migrations=$migrate"
if ($LASTEXITCODE -ne 0) { Fail 'Could not start the deploy workflow.' }

# 4. Find the run that was just created for this commit.
$fullSha = (git rev-parse HEAD).Trim()
$runId = $null
for ($i = 0; $i -lt 12 -and -not $runId; $i++) {
    Start-Sleep -Seconds 5
    $runId = gh run list --workflow $Workflow --branch $Branch --event workflow_dispatch --limit 5 `
        --json databaseId,headSha --jq ".[] | select(.headSha==`"$fullSha`") | .databaseId" | Select-Object -First 1
}
if (-not $runId) { Fail 'Workflow started but its run was not found. Check the Actions tab on GitHub.' }

$url = gh run view $runId --json url --jq '.url'
Write-Host "Pipeline started: $url" -ForegroundColor Green
Write-Host 'If the production environment has required reviewers, approve the run on GitHub.' -ForegroundColor Yellow
if ($NoWatch) { exit 0 }

gh run watch $runId --exit-status
if ($LASTEXITCODE -ne 0) {
    Fail "Deploy FAILED. Open $url for the logs. A failed live check rolls traffic back automatically; the database is never rolled back."
}
Write-Host "Deploy complete: $sha is live." -ForegroundColor Green
