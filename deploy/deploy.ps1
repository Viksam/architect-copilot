# Deploy the Adaptive Retail Layout Co-pilot to Google Cloud Run (Windows/PowerShell).
#
# Prerequisites: the gcloud CLI installed and authenticated (`gcloud auth login`)
# against a billing-enabled project, and a service-account key JSON to store in
# Secret Manager (pass its path with -SaKeyFile the first time).
#
# Usage:
#   .\deploy\deploy.ps1 -Project my-gcp-project -SaKeyFile .\gcp_service_account.json
#   .\deploy\deploy.ps1 -Project my-gcp-project   # re-deploy (secret already exists)
param(
    [Parameter(Mandatory = $true)][string]$Project,
    [string]$Region = "us-central1",
    [string]$Repo = "copilot",
    [string]$Service = "retail-copilot",
    [string]$SaKeySecret = "gcp-sa-key",
    [string]$SaKeyFile = ""
)
$ErrorActionPreference = "Stop"
$image = "$Region-docker.pkg.dev/$Project/$Repo/$Service`:latest"

Write-Host "==> Enabling required GCP APIs..."
gcloud services enable `
    run.googleapis.com `
    artifactregistry.googleapis.com `
    cloudbuild.googleapis.com `
    aiplatform.googleapis.com `
    secretmanager.googleapis.com `
    --project $Project

Write-Host "==> Ensuring Artifact Registry repo '$Repo' exists..."
gcloud artifacts repositories describe $Repo --location $Region --project $Project *> $null
if ($LASTEXITCODE -ne 0) {
    gcloud artifacts repositories create $Repo `
        --repository-format docker --location $Region `
        --description "Adaptive Retail Copilot images" --project $Project
}

if ($SaKeyFile -ne "") {
    Write-Host "==> Storing service-account key in Secret Manager secret '$SaKeySecret'..."
    gcloud secrets describe $SaKeySecret --project $Project *> $null
    if ($LASTEXITCODE -ne 0) {
        gcloud secrets create $SaKeySecret --replication-policy automatic --project $Project
    }
    gcloud secrets versions add $SaKeySecret --data-file $SaKeyFile --project $Project
}

Write-Host "==> Building and pushing image via Cloud Build..."
gcloud builds submit --tag $image --project $Project

Write-Host "==> Deploying to Cloud Run..."
gcloud run deploy $Service `
    --image $image `
    --region $Region `
    --platform managed `
    --allow-unauthenticated `
    --port 8080 --memory 2Gi --cpu 2 --timeout 300 `
    --set-env-vars "GCP_PROJECT=$Project,GCP_LOCATION=$Region,USE_VERTEX=1,MARKET_MOCK=0,GEMINI_MODEL=gemini-2.5-flash,EMBEDDING_MODEL=text-embedding-004,SA_KEY_SECRET=$SaKeySecret" `
    --project $Project

Write-Host "==> Done. Service URL:"
gcloud run services describe $Service --region $Region --project $Project --format "value(status.url)"
