# Technical Design Document — Adaptive Retail Layout Co-pilot

## 1. Purpose & Scope

Blue Retail Ventures needs to cut conceptual store-layout design from weeks to
minutes while guaranteeing every layout is **compliant** (building code, leasing
agreement), **brand-aligned** (brand book, fixture catalog), and **locally
adapted** (real-time demand signals). This document describes the architecture,
data contracts, and design decisions of the multi-agent co-pilot that delivers
this.

## 2. System Architecture

A three-agent [LangGraph](https://github.com/langchain-ai/langgraph) pipeline runs
in series. State flows Market Analyst → Layout Strategist → AI Draftsman; the
whole run is wrapped in MLflow tracing.

```mermaid
flowchart TD
    subgraph clients [Clients]
        UI["Streamlit UI<br/>ui/app.py"]
        API["FastAPI<br/>copilot.api.main"]
    end
    subgraph pipeline ["LangGraph pipeline · run_copilot"]
        MA["Market Analyst<br/>pytrends / mock"]
        LS["Layout Strategist<br/>RAG + Pydantic parser"]
        DR["AI Draftsman<br/>matplotlib"]
        MA --> LS --> DR
    end
    subgraph backends [Backends]
        CHROMA[("ChromaDB<br/>./.chroma")]
        LLM["Vertex AI<br/>Gemini + embeddings<br/>offline mock fallback"]
        MLF[("MLflow<br/>./mlruns")]
        ART[/"Floor-plan PNGs<br/>./artifacts/"/]
        SM[("Secret Manager<br/>SA key — deploy only")]
    end
    UI --> pipeline
    API --> pipeline
    LS --> CHROMA
    LS --> LLM
    DR --> ART
    pipeline -.trace.-> MLF
    LLM -.auth.-> SM
```

### 2.1 Agents

| Agent | File | Responsibility |
| --- | --- | --- |
| **Market Analyst** | `src/copilot/agents/market_analyst.py` | Fetches city/state demand signals from Google Trends via `pytrends`, with exponential-backoff retry and a deterministic mock fallback. Emits a `MarketSignals`. |
| **Layout Strategist** | `src/copilot/agents/layout_strategist.py` | RAG core. Retrieves chunks from all source documents in ChromaDB, renders the versioned master prompt, and invokes the LLM with a Pydantic output parser to produce a validated `LayoutPlan`. |
| **AI Draftsman** | `src/copilot/agents/draftsman.py` | Renders the `LayoutPlan` to a 2D PNG floor plan with matplotlib (Agg backend, headless). |

### 2.2 Orchestration & State

`src/copilot/graph.py` assembles a `StateGraph(CopilotState)` with three nodes
and linear edges (`START → market_analyst → layout_strategist → draftsman → END`).
`run_copilot(city, keywords, width, depth)` invokes the compiled graph inside an
MLflow tracking context. `CopilotState` (`src/copilot/state.py`) is the typed
dict threaded between nodes: `city`, `keywords`, store dimensions in, then
`market_signals`, `retrieved_context`, `layout_plan`, `image_path`, `errors` are
progressively added.

## 3. Data Contracts

Pydantic models in `src/copilot/schemas.py` are the single source of truth:

- **`MarketSignals`** — `market` (country/state/city proxy), national & state
  interest-over-time keyword scores, top related queries. `top_keywords(n)`
  surfaces the categories that earn prime real estate.
- **`LayoutPlan`** — `store_width_mm`, `store_depth_mm`, a list of `Zone`
  rectangles (each with `purpose` and nested `Fixture`s), `compliance_notes`
  (how the plan satisfies code/leasing/brand rules, with source attribution), and
  a `rationale`. This is also the structured-output target the Layout Strategist
  binds the LLM to via a LangChain `PydanticOutputParser`.

## 4. RAG & Ingestion

`src/copilot/ingestion/` parses the source documents (`Resources/`), chunks them
(1000-char windows, 150-char overlap), embeds each chunk, and upserts into
ChromaDB with `{source_document, chunk_index}` metadata. `source_label()` maps
filenames to stable labels (`Brand_Book`, `Building_Code`, `Leasing_Agreement`,
`Fixture_Catalog`, `Best_Practices`) so retrieved context — and the compliance
notes that cite it — is traceable to a governing document.

At query time the Layout Strategist fans out several retrieval queries spanning
layout strategy, accessibility minimums, leasing constraints, and fixture
dimensions (`retrieve_context`), de-duplicates hits, and formats a compact,
source-attributed context block into the prompt.

## 5. Models & Provider Selection

The LLM (`src/copilot/llm.py`) and embeddings (`src/copilot/embeddings.py`) each
select a provider at runtime:

- **Vertex AI** (`ChatVertexAI`, `VertexAIEmbeddings`) when `use_vertex` is true —
  auto-detected from `GCP_PROJECT`, or forced via `USE_VERTEX`.
- **Deterministic mock** otherwise (`MockChatModel` synthesizes a schema-valid
  best-practice `LayoutPlan`; `HashEmbeddings` produces stable vectors). This lets
  the entire system — ingestion, graph, API, UI, tests — run offline with zero
  credentials.

Credentials for the Vertex path resolve in `config.py:model_post_init` with strict
precedence: a readable local key file (`GOOGLE_APPLICATION_CREDENTIALS`) always
wins; only on the deployed path (no local key, `GCP_PROJECT` + `SA_KEY_SECRET`
set) is the key fetched from **Google Secret Manager** (`src/copilot/secrets.py`).
Local dev and offline runs therefore never touch Secret Manager.

## 6. Serving, Observability & Security

- **API** — `src/copilot/api/main.py` exposes `POST /generate_layout` and
  `GET /health`. **UI** — `ui/app.py` (Streamlit) calls the API, falling back to
  running the graph in-process.
- **Observability** — `src/copilot/observability.py` wraps every run in an MLflow
  context (`track_run`), logging params, metrics (retrieved-chunk/zone/fixture
  counts, latency) and artifacts (`layout_plan.json`, `market_signals.json`, the
  PNG); LangChain autolog captures LLM/tool calls. All MLflow calls degrade to
  no-ops if the SDK is unavailable.
- **Security** — secrets via Secret Manager on Cloud Run (§5); the runtime service
  account supplies Vertex AI auth. No keys are baked into the image.

## 7. Design Decisions & Deviations from the Brief

These choices diverge from the literal project document and are deliberate:

| Area | Brief | Built | Rationale |
| --- | --- | --- | --- |
| **Vector DB** | Weaviate **or** Pinecone | **ChromaDB** (local, persistent `./.chroma`) | Zero-cost, no external account/network, runs fully offline for grading and CI, and ships prebuilt wheels (no build toolchain). The store is isolated behind a thin `vectorstore.py` facade (`upsert`/`query` + an embedding-function adapter), so swapping in Weaviate/Pinecone is a localized change with no agent code affected. For a single-store conceptual-design workload the managed scale of Weaviate/Pinecone is unnecessary. |
| **LLM model** | "Gemini 2.0 Flash" | `gemini-2.5-flash` (default; env-configurable) | 2.5 Flash supersedes 2.0 Flash in the Vertex model garden. The id is set via `GEMINI_MODEL`, so reverting to `gemini-2.0-flash` (where a project/region can serve it) is a one-line `.env`/env-var change — no code change. |
| **Orchestration** | LangGraph **or** Google ADK | **LangGraph** | Chosen of the two permitted options; mature `StateGraph` fit the linear three-node pipeline. |
| **Observability** | Langfuse **or** MLflow | **MLflow** | Chosen of the two permitted options; local file store needs no extra service. |

## 8. Testing

The offline `pytest` suite (`tests/`) covers schemas, ingestion/vectorstore,
each agent, the API surface, observability, the full graph end-to-end
(`test_graph_e2e.py`), and **layout compliance** (`test_compliance_e2e.py` — zones
within bounds, fixtures within zones, non-overlap, ≥2000 mm accessible
circulation, and compliance-note attribution to `Building_Code`/`Leasing_Agreement`).
All tests run with mock providers — no GCP, network, or credentials required.

## 9. Repository Layout

See the "Project layout" section of `README.md` for the file tree. Deployment
artifacts live at the repo root (`Dockerfile`, `cloudbuild.yaml`) and in
`deploy/`; documentation lives in `docs/`.
