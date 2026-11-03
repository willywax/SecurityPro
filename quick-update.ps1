# RETIRED. This script ran `gcloud run deploy --set-env-vars`, which REPLACED all production env vars (KI-40), and
# deployed from the working tree with a timestamp tag. Releases now go through the pipeline:
#
#   .\deploy.ps1            (see docs/DEPLOYMENT.md)
#
# Arguments are forwarded, so `.\quick-update.ps1 -Service frontend` still works but uses the pipeline.
& "$PSScriptRoot\deploy.ps1" @args
exit $LASTEXITCODE
