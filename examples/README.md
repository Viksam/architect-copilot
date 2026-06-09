# Example outputs

The PNGs in `floor_plans/` are **sample renders** produced by the copilot's
`run_copilot` pipeline (AI Draftsman stage). They are included so you can see what the
system produces without running it.

Each image is a 2D conceptual store floor plan generated for a given city, set of
trending keywords, and store footprint — the final artifact of the
Market Analyst → Layout Strategist → AI Draftsman pipeline.

## Regenerating your own

These are a small representative sample, not the full run history. When you run the
system yourself:

- Fresh floor-plan PNGs are written to `./artifacts/` (see `ARTIFACT_DIR` in
  `.env.example`).
- Every run is traced into local MLflow under `./mlruns/` — params, metrics, and
  artifacts. View them with `mlflow ui --backend-store-uri ./mlruns` (see the main
  `README.md` → "View MLflow").

To produce a layout, follow the main `README.md` setup, then call the API or Streamlit
UI. The defaults run fully offline (mock LLM, embeddings, and Google Trends) with no
credentials required.
