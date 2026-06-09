"""Local MLflow observability for end-to-end copilot runs.

Wraps a full graph invocation in an MLflow run, logging input params, derived
metrics (retrieved chunks, zone/fixture counts, latency) and JSON/PNG artifacts.

The entire module degrades gracefully: if MLflow is not installed or any call
raises, ``track_run`` becomes a no-op and never breaks the pipeline.
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import urlparse

from copilot.config import get_settings

logger = logging.getLogger(__name__)

# URI schemes MLflow accepts as-is for its tracking/registry store. Anything else
# (an empty scheme like ``./mlruns`` or a Windows drive letter like ``C:``) is a
# local filesystem path and must be handed to MLflow as a ``file://`` URI.
_MLFLOW_URI_SCHEMES = frozenset(
    {
        "file",
        "http",
        "https",
        "postgresql",
        "mysql",
        "sqlite",
        "mssql",
        "databricks",
        "databricks-uc",
        "uc",
    }
)


def _normalize_tracking_uri(uri: str) -> str:
    """Return an MLflow-acceptable tracking URI.

    A local filesystem path — relative (``./mlruns``) or absolute (a Windows
    ``C:\\...\\mlruns``) — is converted to a ``file://`` URI. MLflow parses the
    ``C:`` drive letter of a bare Windows path as a URI scheme and rejects it
    (``UnsupportedModelRegistryStoreURIException``), so absolute local paths must
    be expressed as file URIs. Recognized non-file schemes pass through unchanged.
    """
    if not uri:
        return uri
    if urlparse(uri).scheme.lower() in _MLFLOW_URI_SCHEMES:
        return uri
    return Path(uri).expanduser().resolve().as_uri()

# MLflow is optional; never let its absence break the pipeline.
try:  # pragma: no cover - import guard
    import mlflow
except Exception:  # pragma: no cover - import guard
    mlflow = None  # type: ignore[assignment]


class _RunHandle:
    """Handle yielded by :func:`track_run` for logging results mid-run.

    All methods are safe no-ops when MLflow is unavailable or a call fails.
    """

    def __init__(self, start_time: float, active: bool) -> None:
        self._start_time = start_time
        self._active = active

    def log_param(self, key: str, value: Any) -> None:
        """Log a single param, swallowing any failure."""
        if not self._active or mlflow is None:
            return
        try:
            mlflow.log_param(key, value)
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("mlflow.log_param(%s) failed: %s", key, exc)

    def log_metric(self, key: str, value: float) -> None:
        """Log a single metric, swallowing any failure."""
        if not self._active or mlflow is None:
            return
        try:
            mlflow.log_metric(key, value)
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("mlflow.log_metric(%s) failed: %s", key, exc)

    def log_result(self, state: dict) -> None:
        """Log metrics and artifacts derived from the finished graph state."""
        if not self._active or mlflow is None:
            return

        latency_ms = (time.perf_counter() - self._start_time) * 1000.0

        plan = state.get("layout_plan")
        zone_count = 0
        fixture_count = 0
        if plan is not None:
            try:
                zones = getattr(plan, "zones", []) or []
                zone_count = len(zones)
                fixture_count = sum(len(getattr(z, "fixtures", []) or []) for z in zones)
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning("failed deriving zone/fixture counts: %s", exc)

        retrieved_chunks = len(state.get("retrieved_context") or [])

        self.log_metric("retrieved_chunks", retrieved_chunks)
        self.log_metric("zone_count", zone_count)
        self.log_metric("fixture_count", fixture_count)
        self.log_metric("latency_ms", latency_ms)

        self._log_artifacts(state)

    def _log_artifacts(self, state: dict) -> None:
        """Write LayoutPlan/MarketSignals JSON + optional PNG as artifacts."""
        with tempfile.TemporaryDirectory() as tmp:
            plan = state.get("layout_plan")
            if plan is not None:
                self._log_model_json(plan, os.path.join(tmp, "layout_plan.json"))

            signals = state.get("market_signals")
            if signals is not None:
                self._log_model_json(signals, os.path.join(tmp, "market_signals.json"))

            image_path = state.get("image_path")
            if image_path and os.path.exists(image_path):
                try:
                    mlflow.log_artifact(image_path)  # type: ignore[union-attr]
                except Exception as exc:  # pragma: no cover - defensive
                    logger.warning("mlflow.log_artifact(image) failed: %s", exc)

    @staticmethod
    def _log_model_json(model: Any, path: str) -> None:
        """Serialize a pydantic model to JSON and log it as an artifact."""
        try:
            if hasattr(model, "model_dump"):
                payload = model.model_dump()
            elif hasattr(model, "dict"):
                payload = model.dict()
            else:
                payload = model
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=2, default=str)
            mlflow.log_artifact(path)  # type: ignore[union-attr]
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("failed logging artifact %s: %s", path, exc)


@contextmanager
def track_run(inputs: dict) -> Iterator[_RunHandle]:
    """Trace a full copilot graph invocation as a local MLflow run.

    Usage::

        with track_run({"city": ..., "keywords": [...],
                        "store_width_mm": ..., "store_depth_mm": ...}) as run:
            ...  # build final_state
            run.log_result(final_state)

    Degrades to a no-op when MLflow is unavailable or any setup call fails.
    """
    start_time = time.perf_counter()

    if mlflow is None:
        yield _RunHandle(start_time, active=False)
        return

    settings = get_settings()
    active = False
    try:
        # MLflow 3.x gates the local filesystem tracking backend behind an
        # opt-in flag; enable it so the plan's ./mlruns + `mlflow ui` workflow
        # keeps working locally without requiring a database backend.
        os.environ.setdefault("MLFLOW_ALLOW_FILE_STORE", "true")
        mlflow.set_tracking_uri(_normalize_tracking_uri(settings.mlflow_tracking_uri))
        mlflow.set_experiment(settings.mlflow_experiment)
        mlflow.start_run()
        active = True
    except Exception as exc:
        logger.warning("failed to start mlflow run: %s", exc)
        yield _RunHandle(start_time, active=False)
        return

    # autolog is best-effort and may warn or be unavailable.
    try:
        mlflow.langchain.autolog()
    except Exception as exc:  # pragma: no cover - optional dependency
        logger.warning("mlflow.langchain.autolog() unavailable: %s", exc)

    handle = _RunHandle(start_time, active=True)
    _log_params(inputs, settings)

    try:
        yield handle
    finally:
        try:
            mlflow.end_run()
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("mlflow.end_run() failed: %s", exc)


def _log_params(inputs: dict, settings: Any) -> None:
    """Log input + environment params for the run, swallowing failures."""
    keywords = inputs.get("keywords") or []
    try:
        keywords_str = ", ".join(str(k) for k in keywords)
    except Exception:  # pragma: no cover - defensive
        keywords_str = str(keywords)

    params = {
        "city": inputs.get("city"),
        "keywords": keywords_str,
        "store_width_mm": inputs.get("store_width_mm"),
        "store_depth_mm": inputs.get("store_depth_mm"),
        "use_vertex": settings.use_vertex,
        "market_mock": settings.market_mock,
        "gemini_model": settings.gemini_model,
        "embedding_model": settings.embedding_model,
    }
    for key, value in params.items():
        try:
            mlflow.log_param(key, value)  # type: ignore[union-attr]
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("mlflow.log_param(%s) failed: %s", key, exc)
