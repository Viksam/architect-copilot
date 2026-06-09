#!/usr/bin/env bash
# Deploy the Adaptive Retail Layout Co-pilot to Google Cloud Run (macOS/Linux).
#
# Prerequisites: the gcloud CLI installed and authenticated (`gcloud auth login`)
# against a billing-enabled project, and a service-account key JSON to store in
# Secret Manager (pass its path via SA_KEY_FILE the first time).
#
# Usage:
#   PROJECT=my-gcp-project SA_KEY_FILE=./gcp_service_account.json ./deploy/deploy.sh
#   PROJECT=my-gcp-project ./deploy/deploy.sh          # re-deploy (secret exists)
set -euo pipefail

PROJECT="${PROJECT:?set PROJECT=your-gcp-project}"
REGION="${REGION:-us-central1}"
REPO="${REPO:-copilot}"
SERVICE="${SERVICE:-retail-copilot}"
SA_KEY_SECRET="${SA_KEY_SECRET:-gcp-sa-key}"
SA_KEY_FILE="${SA_KEY_FILE:-}"
IMAGE="${REGION}-docker.pkg.dev/${PROJECT}/${REPO}/${SERVICE}:latest"

echo "==> Enabling required GCP APIs..."
gcloud services enable \
    run.googleapis.com \
    artifactregistry.googleapis.com \
    cloudbuild.googleapis.com \
    aiplatform.googleapis.com \
    secretmanager.googleapis.com \
    --project "$PROJECT"

echo "==> Ensuring Artifact Registry repo '$REPO' exists..."
if ! gcloud artifacts repositories describe "$REPO" --location "$REGION" --project "$PROJECT" >/dev/null 2>&1; then
    gcloud artifacts repositories create "$REPO" \
        --repository-format docker --location "$REGION" \
        --description "Adaptive Retail Copilot images" --project "$PROJECT"
fi

if [ -n "$SA_KEY_FILE" ]; then
    echo "==> Storing service-account key in Secret Manager secret '$SA_KEY_SECRET'..."
    if ! gcloud secrets describe "$SA_KEY_SECRET" --project "$PROJECT" >/dev/null 2>&1; then
        gcloud secrets create "$SA_KEY_SECRET" --replication-policy automatic --project "$PROJECT"
    fi
    gcloud secrets versions add "$SA_KEY_SECRET" --data-file "$SA_KEY_FILE" --project "$PROJECT"
fi

echo "==> Building and pushing image via Cloud Build..."
gcloud builds submit --tag "$IMAGE" --project "$PROJECT"

echo "==> Deploying to Cloud Run..."
gcloud run deploy "$SERVICE" \
    --image "$IMAGE" \
    --region "$REGION" \
    --platform managed \
    --allow-unauthenticated \
    --port 8080 --memory 2Gi --cpu 2 --timeout 300 \
    --set-env-vars "GCP_PROJECT=${PROJECT},GCP_LOCATION=${REGION},USE_VERTEX=1,MARKET_MOCK=0,GEMINI_MODEL=gemini-2.5-flash,EMBEDDING_MODEL=text-embedding-004,SA_KEY_SECRET=${SA_KEY_SECRET}" \
    --project "$PROJECT"

echo "==> Done. Service URL:"
gcloud run services describe "$SERVICE" --region "$REGION" --project "$PROJECT" --format "value(status.url)"
