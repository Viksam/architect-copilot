# Adaptive Retail Layout Co-pilot

A multi-agent "Architect Copilot" that turns a city, a handful of trending
product keywords, and a store footprint into a compliant, locally-adapted
conceptual store layout — complete with a rendered 2D floor plan. Three agents
run in series on a [LangGraph](https://github.com/langchain-ai/langgraph)
pipeline: a **Market Analyst** pulls real-time demand signals (Google Trends via
pytrends, or mock), a **Layout Strategist** performs RAG over a local ChromaDB
of brand books, fixture catalogs, building codes and leasing agreements to
author a structured `LayoutPlan`, and an **AI Draftsman** renders that plan to a
PNG with matplotlib. The LLM and embeddings run on Vertex AI (Gemini 2.0 Flash +
`text-embedding-004`) with a fully offline mock fallback, so the entire system
runs with zero credentials. It is served over FastAPI, driven through a
Streamlit UI, and every run is traced into local MLflow.

## Architecture

```mermaid
flowchart TD
    subgraph clients [Clients]
        UI["Streamlit UI<br/>ui/app.py"]
        API["FastAPI<br/>copilot.api.main"]
    end

    subgraph pipeline ["LangGraph pipeline · run_copilot"]
        MA["Market Analyst<br/>pytrends / mock"]
        LS["Layout Strategist<br/>RAG"]
        DR["AI Draftsman<br/>matplotlib"]
        MA --> LS --> DR
    end

    subgraph backends [Backends]
        CHROMA[("ChromaDB<br/>./.chroma")]
        LLM["Vertex AI<br/>Gemini 2.0 Flash + embeddings<br/>offline mock fallback"]
        MLF[("MLflow<br/>./mlruns")]
        ART[/"Floor plan PNGs<br/>./artifacts/"/]
    end

    subgraph ingest [Ingestion pipeline]
        RES[/"Resources/<br/>PDF · TXT · MD"/]
        ING["load -> chunk -> embed -> upsert<br/>copilot.ingestion.ingest"]
        RES --> ING --> CHROMA
    end

    UI --> pipeline
    API --> pipeline
    LS --> CHROMA
    LS --> LLM
    DR --> ART
    pipeline -.trace.-> MLF
```

## Documentation

- **[Technical Design Document](docs/TECHNICAL_DESIGN.md)** — architecture, data
  contracts, RAG/ingestion, provider selection, and design decisions/deviations.
- **[User Guide](docs/USER_GUIDE.md)** — for architects: generating and
  interpreting layouts.
- **[Deployment Manual](docs/DEPLOYMENT.md)** — step-by-step GCP Cloud Run
  deployment (`cloudbuild.yaml` + `deploy/deploy.ps1`/`deploy.sh`).

## Prerequisites

- Python 3.11
- The dependencies in `requirements.txt` (installed below)
- No GCP credentials are needed for offline mock mode. For real Vertex AI you
  need a GCP project and a service-account key (see
  [Enabling real Vertex AI](#enabling-real-vertex-ai)).

## Setup

Create and activate a virtual environment first, so dependencies are installed
in an isolated environment rather than your global Python:

**macOS / Linux (bash/zsh):**

```bash
python3.11 -m venv .venv
source .venv/bin/activate
```

**Windows (PowerShell):**

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

> If PowerShell blocks activation with a script-execution error, allow it for
> your user once with
> `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, then re-run the
> activate command. In `cmd.exe` use `.\.venv\Scripts\activate.bat` instead.

With the environment active (your prompt shows `(.venv)`), install the
dependencies and the `copilot` package:

```bash
pip install -r requirements.txt
pip install -e .       # registers the `copilot` package (recommended)
cp .env.example .env   # optional; defaults already run offline
```

The `copilot` package lives under `src/`, so Python needs `src` on its import
path. **`pip install -e .` (above) handles this permanently** — once it's done,
the `python -m copilot...` / `uvicorn copilot...` commands below work as-is and
you can ignore the `PYTHONPATH=src` prefix. (As an alternative to the editable
install you can set `PYTHONPATH=src` per command, but it must be exported using
your shell's syntax — see the note below.)

> **Windows / PowerShell users:** the `VAR=value command` prefix shown in the
> commands below is bash syntax and is silently ignored by PowerShell (this is
> the usual cause of `ModuleNotFoundError: No module named 'copilot'`). After
> `pip install -e .` you don't need `PYTHONPATH` at all; set any other variables
> on their own line first, e.g.:
>
> ```powershell
> $env:MARKET_MOCK = "1"
> python -m pytest -q
> ```
>
> In `cmd.exe` use `set MARKET_MOCK=1` on its own line instead.

## Ingest documents

Build the local ChromaDB index from the source documents in `Resources/`. In
offline mock mode this uses deterministic mock embeddings — no GCP required.

```bash
python -m copilot.ingestion.ingest --resources ./Resources
```

This creates/updates `./.chroma`. Re-runs are idempotent (stable chunk ids).

## Run tests

```bash
PYTHONPATH=src MARKET_MOCK=1 python -m pytest -q
```

## Run the API

```bash
PYTHONPATH=src MARKET_MOCK=1 uvicorn copilot.api.main:app --reload
```

Endpoints: `GET /health` and `POST /generate_layout`. Sample request:

```bash
curl -s -X POST http://127.0.0.1:8000/generate_layout \
  -H "Content-Type: application/json" \
  -d '{
        "city": "Surat",
        "keywords": ["iPhone 15", "gaming laptop"],
        "store_width_mm": 12000,
        "store_depth_mm": 9000
      }'
```

The response contains the `layout_plan`, the `image_path` of the rendered floor
plan (written under `./artifacts`), and the `market_signals`.

## Run the Streamlit UI

```bash
PYTHONPATH=src MARKET_MOCK=1 streamlit run ui/app.py
```

## View MLflow

Every `run_copilot` invocation is traced as a local MLflow run (params, metrics,
and JSON/PNG artifacts) under `./mlruns`:

```bash
mlflow ui --backend-store-uri ./mlruns
```

## Enabling real Vertex AI

By default (no `GCP_PROJECT`) the system uses offline mock LLM, embeddings, and
market signals. To use live Vertex AI Gemini 2.0 Flash and embeddings, set these
in your `.env` (recommended — works identically on every OS):

```dotenv
GCP_PROJECT=your-gcp-project
GCP_LOCATION=us-central1
GOOGLE_APPLICATION_CREDENTIALS=./gcp_service_account.json
USE_VERTEX=1
MARKET_MOCK=0   # use live Google Trends (set to 1 to keep mock market data)
```

The app loads these from `.env` and, for `GOOGLE_APPLICATION_CREDENTIALS`,
exports the (absolute-resolved) path into the process environment so the Google
auth library picks it up — no need to `export` it in your shell first. A
**relative** key path is resolved against the project root, so dropping the JSON
key next to `.env` and referencing it as `./gcp_service_account.json` just works.
On bash you can equivalently `export` these variables instead of using `.env`.

`USE_VERTEX` is auto-detected from `GCP_PROJECT`; set it explicitly to force a
provider. Re-run ingestion after switching providers so the index embeddings
match the active embedding model.

Make sure `GEMINI_MODEL` names a model your project and region can actually
serve — an inaccessible or retired model (e.g. an older `gemini-2.0-flash`)
returns a `404 Publisher Model ... not found`. List available models in the
Vertex AI model garden if you hit this.

**Behind a TLS-inspecting proxy / corporate egress gateway:** the Gemini chat
client talks gRPC, which uses its own bundled CA roots and ignores
`SSL_CERT_FILE`/`REQUESTS_CA_BUNDLE`. If you see gRPC `CERTIFICATE_VERIFY_FAILED`
errors (the REST-based embeddings work but chat fails), point gRPC at the same
CA bundle:

```bash
export GRPC_DEFAULT_SSL_ROOTS_FILE_PATH=/etc/ssl/certs/ca-certificates.crt
```

## Project layout

```
adaptive-retail-copilot/
├── Dockerfile                 # Cloud Run-ready FastAPI image
├── cloudbuild.yaml            # build -> push (Artifact Registry) -> deploy (Cloud Run)
├── deploy/                    # gcloud deploy scripts (deploy.ps1 / deploy.sh)
├── docs/                      # Technical Design, User Guide, Deployment Manual
├── .env.example               # documented configuration
├── requirements.txt
├── pyproject.toml
├── Resources/                 # source documents ingested into ChromaDB
├── prompts/                   # LLM prompt templates
│   └── layout_strategist_v1.md
├── src/copilot/
│   ├── config.py              # env-driven settings
│   ├── schemas.py             # Pydantic contracts (LayoutPlan, MarketSignals, ...)
│   ├── state.py               # LangGraph CopilotState
│   ├── llm.py                 # Gemini / mock chat model
│   ├── embeddings.py          # Vertex / mock embeddings
│   ├── vectorstore.py         # ChromaDB collection helpers
│   ├── secrets.py             # Secret Manager access (deployed credential path)
│   ├── observability.py       # MLflow run tracking
│   ├── graph.py               # build_graph + run_copilot
│   ├── agents/
│   │   ├── market_analyst.py
│   │   ├── layout_strategist.py
│   │   └── draftsman.py
│   ├── ingestion/
│   │   ├── loaders.py
│   │   ├── chunk.py
│   │   └── ingest.py          # CLI: python -m copilot.ingestion.ingest
│   └── api/
│       └── main.py            # FastAPI app
├── ui/app.py                  # Streamlit UI
└── tests/                     # pytest suite (incl. test_graph_e2e.py)
```

## Configuration

All settings are environment-driven (see `src/copilot/config.py` and
`.env.example`). Leaving `GCP_PROJECT` empty with `MARKET_MOCK=1` runs fully
offline.

| Variable | Default | Description |
| --- | --- | --- |
| `GCP_PROJECT` | _(empty)_ | GCP project id; empty = offline mock LLM/embeddings |
| `GCP_LOCATION` | `us-central1` | Vertex AI region |
| `GEMINI_MODEL` | `gemini-2.5-flash` | Gemini chat model for the Layout Strategist (must be accessible to your project/region) |
| `EMBEDDING_MODEL` | `text-embedding-004` | Vertex AI embedding model |
| `USE_VERTEX` | _(auto)_ | Force provider; empty auto-detects from `GCP_PROJECT` |
| `GOOGLE_APPLICATION_CREDENTIALS` | _(empty)_ | Path to GCP service-account key (real Vertex only); a readable file here disables the Secret Manager path |
| `SA_KEY_SECRET` | _(empty)_ | Deploy-only: Secret Manager secret holding the SA key JSON; used only when no local key file exists |
| `CHROMA_DIR` | `./.chroma` | Persistent ChromaDB directory |
| `CHROMA_COLLECTION` | `retail_documents` | ChromaDB collection name |
| `EMBEDDING_DIM` | `768` | Embedding vector dimension |
| `MARKET_MOCK` | `false` | `1` = mock Google Trends instead of live pytrends |
| `MLFLOW_TRACKING_URI` | `./mlruns` | MLflow tracking store |
| `MLFLOW_EXPERIMENT` | `adaptive-retail-copilot` | MLflow experiment name |
| `ARTIFACT_DIR` | `./artifacts` | Output directory for rendered floor-plan PNGs |

## Outputs

- Rendered floor-plan PNGs land in `./artifacts`.
- MLflow traces (params, metrics, artifacts) land in `./mlruns`.
