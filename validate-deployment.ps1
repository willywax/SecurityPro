# Read-only deployment preflight. Exit code 0 = ready to run .\deploy.ps1, 1 = fix the listed problems.
# Does NOT call gcloud and does NOT read backend/.env or any key file.
# Checks: GitHub CLI + login, pipeline files, GitHub secrets exist (names only), branch, clean tracked tree.

$ErrorActionPreference = 'Continue'
Set-Location $PSScriptRoot
$Branch = 'emergent'
$failed = $false

function Pass($m) { Write-Host "  ok   $m" -ForegroundColor Green }
function Bad($m)  { Write-Host "  FAIL $m" -ForegroundColor Red; $script:failed = $true }

Write-Host 'Deployment preflight' -ForegroundColor Cyan

# GitHub CLI
if (Get-Command gh -ErrorAction SilentlyContinue) {
    Pass 'GitHub CLI (gh) installed'
    gh auth status *> $null
    if ($LASTEXITCODE -eq 0) { Pass 'gh is logged in' } else { Bad "gh is not logged in (run 'gh auth login')" }
} else {
    Bad 'GitHub CLI (gh) is not installed (https://cli.github.com)'
}

# Pipeline files
foreach ($file in @('.github/workflows/deploy.yml', '.github/workflows/ci.yml', '.github/actions/cloudrun-release/action.yml',
                    'backend/Dockerfile', 'backend/cloudbuild.yaml', 'frontend/Dockerfile', 'frontend/cloudbuild.yaml', '.gcloudignore')) {
    if (Test-Path $file) { Pass $file } else { Bad "$file is missing" }
}

# Branch and tree
$current = (git rev-parse --abbrev-ref HEAD).Trim()
if ($current -eq $Branch) { Pass "on branch $Branch" } else { Bad "on branch '$current'; deploys run from '$Branch'" }
$dirty = git status --porcelain --untracked-files=no
if (-not $dirty) { Pass 'no uncommitted changes to tracked files' } else { Bad 'uncommitted changes (commit or stash them; the pipeline builds the pushed commit)' }

# GitHub secrets (names only; values are never shown)
if ((Get-Command gh -ErrorAction SilentlyContinue) -and $LASTEXITCODE -eq 0) {
    $repoSecrets = gh secret list --json name --jq '.[].name' 2>$null
    foreach ($name in @('GCP_WORKLOAD_IDENTITY_PROVIDER', 'GCP_DEPLOY_SERVICE_ACCOUNT')) {
        if ($repoSecrets -contains $name) { Pass "repository secret $name" } else { Bad "repository secret $name is missing (docs/DEPLOYMENT.md, one-time setup)" }
    }
    $envSecrets = gh secret list --env production --json name --jq '.[].name' 2>$null
    if ($LASTEXITCODE -ne 0) {
        Bad "GitHub environment 'production' not found (docs/DEPLOYMENT.md, one-time setup)"
    } elseif (($envSecrets -contains 'DATABASE_URL') -or ($repoSecrets -contains 'DATABASE_URL')) {
        Pass 'secret DATABASE_URL (used only by the migration gate)'
    } else {
        Bad "secret DATABASE_URL is missing from the 'production' environment"
    }
}

if ($failed) { Write-Host 'Preflight FAILED.' -ForegroundColor Red; exit 1 }
Write-Host 'Preflight passed.' -ForegroundColor Green
exit 0
