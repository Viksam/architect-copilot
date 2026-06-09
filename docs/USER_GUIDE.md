# User Guide — Adaptive Retail Layout Co-pilot (for Architects)

This guide is for the architects and store-design team who **use** the co-pilot.
It assumes the app is already running (locally or on Cloud Run). For setup and
deployment see `README.md` and `docs/DEPLOYMENT.md`.

## 1. What the co-pilot does

Give it a **city**, a few **trending product keywords**, and a **store footprint**.
It returns a conceptual store layout that is:

- **Locally adapted** — the highest-interest categories get prime real estate
  (the Power Wall and Experience Zone).
- **Compliant** — accessible circulation widths and leasing constraints are
  honored, with each rule traced back to its source document.
- **Brand-aligned** — fixtures use real Blue Retail catalog codes.

You get a rendered 2D floor-plan PNG plus the structured plan behind it.

## 2. Launching the interface

```bash
# from the project root, with the package installed (see README "Setup")
streamlit run ui/app.py
```

The UI opens in your browser. (If your team runs a shared deployment, just open
the Cloud Run URL — no local setup needed.)

## 3. Generating a layout

In the sidebar, fill in:

| Field | Example | Notes |
| --- | --- | --- |
| **City** | `Surat` | Target market. Drives local trend lookup and the layout rationale. |
| **Keywords** | `iPhone 15, gaming laptop` | Product categories to feature. Comma-separated. The top one anchors the Power Wall. |
| **Store width (mm)** | `12000` | Footprint width (X). Origin (0,0) is the front-left; the entrance runs along the front (Y=0) edge. |
| **Store depth (mm)** | `9000` | Footprint depth (Y). |
| **API base URL** | _(default)_ | Leave as-is to call the local/deployed API; the UI falls back to running in-process if the API is unreachable. |

Click **Generate**. A run takes seconds (longer on the first live-Vertex call).

## 4. Reading the output

- **Floor plan (PNG)** — color-coded zones laid out front-to-back. The entrance
  is along the bottom edge; expect a Decompression Zone at the front, a central
  Circulation Path, a Power Wall on the right, Checkout on the left, and a Rear
  Anchor at the back.
- **Zones & fixtures** — each zone lists its `purpose` and any placed fixtures
  (e.g. `BRV-FX-HP03 — Hero Product Pedestal`). Fixtures always sit inside their
  zone.
- **Market signals** — the demand data that shaped the layout (national/state
  interest scores, related queries).
- **Compliance notes** — the key panel for sign-off: each note states how the
  plan satisfies a rule and cites the governing document, e.g.
  *"Primary circulation path is ≥2000 mm wide, satisfying NBC 2016 accessible
  route minimums (Building_Code)."* Use these to verify code/leasing adherence
  before taking a concept forward.
- **Rationale** — a short narrative connecting the local signals and retrieved
  guidance to the spatial decisions.

## 5. Tuning the result

- **Feature different categories** — reorder/replace keywords; the first keyword
  drives the Power Wall.
- **Change the footprint** — adjust width/depth to match the actual leased space;
  zones rescale to fit within bounds.
- **Adjust strategy wording** — the layout logic lives in the versioned prompt
  `prompts/layout_strategist_v1.md`. Editing it (e.g. circulation direction,
  decompression depth) changes future layouts; keep versions for traceability.
- **Refresh source documents** — if the brand book, fixture catalog, building
  code, or leasing agreement changes, re-run ingestion
  (`python -m copilot.ingestion.ingest --resources ./Resources`) so retrieval and
  compliance notes reflect the latest text.

## 6. Troubleshooting

| Symptom | Likely cause / fix |
| --- | --- |
| Compliance notes/context look generic | The ChromaDB index is empty — run ingestion (above). |
| `ModuleNotFoundError: copilot` | Package not installed — run `pip install -e .` (see README). |
| Live trends look like sample data | `MARKET_MOCK=1` is set (offline mock). Set `MARKET_MOCK=0` for live pytrends. |
| Live Vertex returns `404 ... model not found` | `GEMINI_MODEL` isn't served by your project/region — pick an available model in the Vertex model garden. |
| UI can't reach the API | Check the API base URL; the UI auto-falls back to in-process generation, which still works. |

## 7. Where outputs go

Rendered PNGs are written to `./artifacts`. Every run is traced into MLflow
(`./mlruns`); browse it with `mlflow ui --backend-store-uri ./mlruns` to review
parameters, metrics, and the saved plan/image artifacts for any past run.
