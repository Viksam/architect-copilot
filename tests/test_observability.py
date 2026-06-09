"""Tests for local MLflow observability (graceful and no-op safe)."""
from __future__ import annotations

import pytest

import copilot.config
import copilot.observability as observability
from copilot.observability import track_run
from copilot.schemas import (
    Fixture,
    KeywordSignal,
    LayoutPlan,
    MarketSignals,
    Zone,
)


def _make_state(image_path: str) -> dict:
    """Build a small but complete fake final graph state."""
    plan = LayoutPlan(
        store_width_mm=12000,
        store_depth_mm=9000,
        zones=[
            Zone(
                name="Decompression Zone",
                purpose="Welcome shoppers",
                x=0,
                y=0,
                w=3000,
                h=3000,
                fixtures=[
                    Fixture(code="BRV-FX-HP03", name="Hero Plinth", x=500, y=500),
                ],
            ),
            Zone(
                name="Power Wall",
                purpose="Showcase iPhone 15",
                x=3000,
                y=0,
                w=3000,
                h=3000,
                fixtures=[],
            ),
        ],
        compliance_notes=["2m egress maintained"],
        rationale="Locally adapted for Surat.",
    )
    signals = MarketSignals(
        interest_over_time_state=[KeywordSignal(keyword="iPhone 15", score=88.0)],
    )
    return {
        "city": "Surat",
        "keywords": ["iPhone 15"],
        "store_width_mm": 12000,
        "store_depth_mm": 9000,
        "market_signals": signals,
        "retrieved_context": [
            {"text": "chunk a", "source_document": "doc1", "score": 0.9},
            {"text": "chunk b", "source_document": "doc2", "score": 0.8},
        ],
        "layout_plan": plan,
        "image_path": image_path,
    }


def test_track_run_logs(tmp_path, monkeypatch):
    """track_run runs without error and, if mlflow is present, writes run data."""
    tracking_dir = tmp_path / "mlruns"
    monkeypatch.setenv("MLFLOW_TRACKING_URI", str(tracking_dir))
    monkeypatch.setenv("MLFLOW_EXPERIMENT", "test-observability")
    copilot.config.get_settings.cache_clear()

    img = tmp_path / "layout.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\n fake png bytes")

    state = _make_state(str(img))

    inputs = {
        "city": "Surat",
        "keywords": ["iPhone 15"],
        "store_width_mm": 12000,
        "store_depth_mm": 9000,
    }

    # Must never raise regardless of mlflow availability.
    with track_run(inputs) as run:
        run.log_result(state)

    # Prove data was written only when mlflow is actually installed. Use a
    # file:// URI (matching what observability now hands MLflow): a bare absolute
    # Windows path is mis-parsed by MLflow as a drive-letter URI scheme.
    mlflow = pytest.importorskip("mlflow")
    mlflow.set_tracking_uri(tracking_dir.resolve().as_uri())
    mlflow.set_experiment("test-observability")
    runs = mlflow.search_runs(experiment_names=["test-observability"])
    assert len(runs) >= 1

    copilot.config.get_settings.cache_clear()


def test_track_run_noop_safe(monkeypatch, tmp_path):
    """With mlflow unavailable, track_run + log_result are safe no-ops."""
    monkeypatch.setattr(observability, "mlflow", None)

    img = tmp_path / "layout.png"
    img.write_bytes(b"fake")
    state = _make_state(str(img))

    inputs = {
        "city": "Surat",
        "keywords": ["iPhone 15"],
        "store_width_mm": 12000,
        "store_depth_mm": 9000,
    }

    with track_run(inputs) as run:
        # Passthrough helpers and log_result must not raise.
        run.log_param("city", "Surat")
        run.log_metric("foo", 1.0)
        run.log_result(state)
