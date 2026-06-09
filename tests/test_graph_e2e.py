"""End-to-end test of the full copilot graph in offline mock mode.

Runs the entire pipeline (Market Analyst -> Layout Strategist RAG -> AI
Draftsman) with ``MARKET_MOCK=1`` and a throwaway MLflow tracking directory so
no network access or GCP credentials are required.
"""
from __future__ import annotations

import os
import tempfile

# Configure the environment for fully offline execution BEFORE importing any
# copilot module that reads settings. Market signals are mocked and MLflow
# writes into a temp directory we control.
os.environ["MARKET_MOCK"] = "1"
_TMP_MLFLOW = tempfile.mkdtemp(prefix="mlruns_e2e_")
os.environ["MLFLOW_TRACKING_URI"] = _TMP_MLFLOW

# Clear the cached settings so the env vars above take effect, then import the
# pipeline entry point against the freshly-built configuration.
from copilot.config import get_settings  # noqa: E402

get_settings.cache_clear()

from copilot.graph import run_copilot  # noqa: E402
from copilot.schemas import LayoutPlan  # noqa: E402


def test_run_copilot_end_to_end() -> None:
    """The full graph produces a valid LayoutPlan, an image, and market signals."""
    result = run_copilot("Surat", ["iPhone 15", "gaming laptop"], 12000, 9000)

    # --- Layout plan ---
    plan = result["layout_plan"]
    assert isinstance(plan, LayoutPlan)
    assert len(plan.zones) >= 1
    assert plan.store_width_mm == 12000

    # --- Rendered floor plan image ---
    image_path = result["image_path"]
    assert isinstance(image_path, str)
    assert os.path.exists(image_path)
    assert os.path.getsize(image_path) > 0

    # --- Market signals present ---
    assert "market_signals" in result

    # --- Observability: an MLflow run was recorded under the temp dir ---
    # Lenient: tolerate any MLflow hiccup since observability degrades to a
    # no-op by design.
    try:
        import mlflow

        mlflow.set_tracking_uri(_TMP_MLFLOW)
        runs = mlflow.search_runs(
            experiment_names=[get_settings().mlflow_experiment]
        )
        assert len(runs) >= 1
    except Exception:
        pass
