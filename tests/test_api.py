"""Offline, deterministic tests for the FastAPI surface.

Environment is configured for mock market data and a temp MLflow store
*before* importing the app, so the pipeline never touches the network.
"""
from __future__ import annotations

import os
import tempfile

# Force offline/deterministic behavior before app import.
os.environ["MARKET_MOCK"] = "1"
os.environ.setdefault(
    "MLFLOW_TRACKING_URI", os.path.join(tempfile.mkdtemp(), "mlruns")
)

from copilot.config import get_settings  # noqa: E402

get_settings.cache_clear()

from fastapi.testclient import TestClient  # noqa: E402

from copilot.api.main import app  # noqa: E402

client = TestClient(app)


def test_health() -> None:
    """Health endpoint reports ok."""
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_generate_layout() -> None:
    """generate_layout returns a populated plan for a Surat store."""
    resp = client.post(
        "/generate_layout",
        json={
            "city": "Surat",
            "keywords": ["iPhone 15"],
            "store_width_mm": 12000,
            "store_depth_mm": 9000,
        },
    )
    assert resp.status_code == 200
    body = resp.json()

    plan = body["layout_plan"]
    assert plan
    assert len(plan["zones"]) >= 1
    assert plan["store_width_mm"] == 12000
    assert isinstance(body["image_path"], str)
