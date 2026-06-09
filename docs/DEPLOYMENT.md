# Deployment Manual — GCP (Cloud Run)

Step-by-step instructions to deploy the Adaptive Retail Layout Co-pilot to Google
Cloud Run, with images in Artifact Registry, Vertex AI for the LLM/embeddings, and
the service-account key held in Secret Manager.

The fastest path is the helper script in §4. Sections §2–§3 explain the one-time
setup it performs; §5 covers Cloud Build; §6 verifies the deployment.

## 1. Prerequisites

- A GCP project with **billing enabled**.
- The [`gcloud` CLI](https://cloud.google.com/sdk/docs/install) installed and
  authenticated: `gcloud auth login` and `gcloud config set project PROJECT_ID`.
- A **service-account key JSON** for a service account that can call Vertex AI
  (role `roles/aiplatform.user`). This is stored in Secret Manager and read by the
  service at runtime — it is never baked into the image.
- Docker is **not** required locally; image builds run in Cloud Build.

Set a shell variable used throughout:

```bash
export PROJECT=your-gcp-project   # PowerShell: $env:PROJECT="your-gcp-project"
export REGION=us-central1
```

## 2. Enable APIs

```bash
gcloud services enable \
  run.googleapis.com \
  artifactregistry.googleapis.com \
  cloudbuild.googleapis.com \
  aiplatform.googleapis.com \
  secretmanager.googleapis.com \
  --project "$PROJECT"
```

## 3. Create the Artifact Registry repo and the secret

```bash
# Docker image repository
gcloud artifacts repositories create copilot \
  --repository-format docker --location "$REGION" \
  --description "Adaptive Retail Copilot images" --project "$PROJECT"

# Store the SA key JSON as a secret named "gcp-sa-key"
gcloud secrets create gcp-sa-key --replication-policy automatic --project "$PROJECT"
gcloud secrets versions add gcp-sa-key \
  --data-file ./gcp_service_account.json --project "$PROJECT"
```

Grant the Cloud Run **runtime** service account permission to read the secret
(by default that is the Compute Engine default SA; substitute your own if you set
one on the service):

```bash
PROJECT_NUMBER=$(gcloud projects describe "$PROJECT" --format 'value(projectNumber)')
gcloud secrets add-iam-policy-binding gcp-sa-key \
  --member "serviceAccount:${PROJECT_NUMBER}-compute@developer.gserviceaccount.com" \
  --role roles/secretmanager.secretAccessor --project "$PROJECT"
```

## 4. Deploy with the helper script (recommended)

The scripts perform §2–§3 idempotently, build & push via Cloud Build, then deploy.

**Windows (PowerShell):**

```powershell
.\deploy\deploy.ps1 -Project $env:PROJECT -SaKeyFile .\gcp_service_account.json
# Re-deploys later (secret already exists):
.\deploy\deploy.ps1 -Project $env:PROJECT
```

**macOS / Linux (bash):**

```bash
PROJECT=$PROJECT SA_KEY_FILE=./gcp_service_account.json ./deploy/deploy.sh
# Re-deploys later:
PROJECT=$PROJECT ./deploy/deploy.sh
```

Optional parameters (both scripts): region, Artifact Registry repo, Cloud Run
service name, and the secret name (defaults: `us-central1`, `copilot`,
`retail-copilot`, `gcp-sa-key`).

The script prints the public **service URL** on success.

## 5. Deploy with Cloud Build (alternative)

`cloudbuild.yaml` runs the same build → push → deploy pipeline:

```bash
gcloud builds submit --config cloudbuild.yaml \
  --substitutions=_REGION=$REGION,_REPO=copilot,_SERVICE=retail-copilot,_SA_KEY_SECRET=gcp-sa-key \
  --project "$PROJECT"
```

This requires §2–§3 to have been done already (the script in §4 does them for
you). To wire it to a Git trigger, point a Cloud Build trigger at this file.

### Runtime configuration

The deploy sets these Cloud Run env vars (edit in the script / `cloudbuild.yaml`):

| Variable | Value | Purpose |
| --- | --- | --- |
| `GCP_PROJECT` | your project | Enables the Vertex AI provider |
| `GCP_LOCATION` | `us-central1` | Vertex AI region |
| `USE_VERTEX` | `1` | Force the real provider |
| `MARKET_MOCK` | `0` | Use live Google Trends |
| `GEMINI_MODEL` | `gemini-2.5-flash` | Must be servable by your project/region |
| `EMBEDDING_MODEL` | `text-embedding-004` | Vertex embedding model |
| `SA_KEY_SECRET` | `gcp-sa-key` | Secret Manager secret holding the SA key JSON |

At startup the app finds no local key file, sees `GCP_PROJECT` + `SA_KEY_SECRET`,
and pulls the key from Secret Manager (`src/copilot/config.py`).

> **Note on the document index.** The image builds the ChromaDB index lazily; an
> empty index still yields a layout but without retrieved context. To ship a
> populated index, either uncomment the ingest `RUN` line in the `Dockerfile` (it
> uses offline mock embeddings) or run ingestion against a mounted volume. For
> retrieval embeddings that match live Vertex, run ingestion with the same
> `EMBEDDING_MODEL` in an environment that has credentials.

## 6. Verify the deployment

```bash
URL=$(gcloud run services describe retail-copilot --region "$REGION" \
  --project "$PROJECT" --format 'value(status.url)')

curl -s "$URL/health"

curl -s -X POST "$URL/generate_layout" \
  -H "Content-Type: application/json" \
  -d '{"city":"Surat","keywords":["iPhone 15","gaming laptop"],
       "store_width_mm":12000,"store_depth_mm":9000}'
```

`/health` should return OK; `/generate_layout` should return a JSON body with
`layout_plan`, `image_path`, and `market_signals`.

## 7. Updating & rollback

- **Update:** re-run the script in §4 (or §5). Each build is tagged with its
  `BUILD_ID` and pushed alongside `:latest`.
- **Rollback:** `gcloud run services update-traffic retail-copilot --region $REGION
  --to-revisions REVISION=100` to shift traffic to a previous revision.

## 8. Teardown

```bash
gcloud run services delete retail-copilot --region "$REGION" --project "$PROJECT"
gcloud artifacts repositories delete copilot --location "$REGION" --project "$PROJECT"
gcloud secrets delete gcp-sa-key --project "$PROJECT"
```
