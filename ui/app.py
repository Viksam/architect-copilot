"""Streamlit UI for the Adaptive Retail Layout Co-pilot.

An architect-facing front end that collects a store brief (city, trending
keywords, store footprint), runs the copilot pipeline, and renders the
resulting floor-plan image, layout plan, and market signals.

Generation prefers the FastAPI service (``POST /generate_layout``) and falls
back to running :func:`copilot.graph.run_copilot` in-process when the API is
unreachable. Run with::

    streamlit run ui/app.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import requests
import streamlit as st

# --------------------------------------------------------------------------- #
# Make ``copilot`` importable when launched via ``streamlit run ui/app.py``.
# --------------------------------------------------------------------------- #
_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))


# --------------------------------------------------------------------------- #
# Pure helpers
# --------------------------------------------------------------------------- #
def parse_keywords(raw: str) -> list[str]:
    """Split a comma/newline-separated string into a clean keyword list."""
    parts: list[str] = []
    for line in raw.replace(",", "\n").splitlines():
        token = line.strip()
        if token:
            parts.append(token)
    return parts


def _to_dict(obj: Any) -> dict:
    """Coerce a pydantic model or plain dict into a dict."""
    if obj is None:
        return {}
    if isinstance(obj, dict):
        return obj
    if hasattr(obj, "model_dump"):
        return obj.model_dump()
    if hasattr(obj, "dict"):
        return obj.dict()
    return dict(obj)


# --------------------------------------------------------------------------- #
# Result rendering
# --------------------------------------------------------------------------- #
def render_layout_image(image_path: str | None) -> None:
    """Render the floor-plan PNG if the path exists on disk."""
    st.subheader("Floor plan")
    if image_path and Path(image_path).is_file():
        st.image(image_path, caption=image_path, use_container_width=True)
    else:
        st.warning(f"Layout image not found on disk: {image_path!r}")


def render_layout_plan(plan: dict) -> None:
    """Render store dimensions, zones, compliance notes, and rationale."""
    st.subheader("Layout plan")

    col_w, col_d = st.columns(2)
    col_w.metric("Store width (mm)", plan.get("store_width_mm", "—"))
    col_d.metric("Store depth (mm)", plan.get("store_depth_mm", "—"))

    zones = plan.get("zones", []) or []
    st.markdown(f"**Zones ({len(zones)})**")
    if zones:
        zone_rows = [
            {
                "name": z.get("name", ""),
                "purpose": z.get("purpose", ""),
                "x": z.get("x"),
                "y": z.get("y"),
                "w": z.get("w"),
                "h": z.get("h"),
                "#fixtures": len(z.get("fixtures", []) or []),
            }
            for z in zones
        ]
        st.dataframe(zone_rows, use_container_width=True)
    else:
        st.info("No zones returned.")

    notes = plan.get("compliance_notes", []) or []
    st.markdown("**Compliance notes**")
    if notes:
        for note in notes:
            st.markdown(f"- {note}")
    else:
        st.caption("No compliance notes.")

    rationale = plan.get("rationale", "")
    st.markdown("**Rationale**")
    st.write(rationale or "_No rationale provided._")


def render_market_signals(signals: dict) -> None:
    """Render top keywords and state-level interest scores."""
    st.subheader("Market signals")

    state_scores = signals.get("interest_over_time_state", []) or []
    national_scores = signals.get("interest_over_time_national", []) or []
    source = state_scores or national_scores

    top = [s.get("keyword", "") for s in source[:5]]
    if top:
        st.markdown("**Top keywords:** " + ", ".join(top))

    st.markdown("**State-level interest scores**")
    if state_scores:
        st.dataframe(
            [
                {"keyword": s.get("keyword", ""), "score": s.get("score")}
                for s in state_scores
            ],
            use_container_width=True,
        )
    else:
        st.caption("No state-level signals (showing national fallback above).")


# --------------------------------------------------------------------------- #
# Generation paths
# --------------------------------------------------------------------------- #
def generate_via_api(base_url: str, payload: dict) -> dict:
    """Call the FastAPI ``/generate_layout`` endpoint and return its JSON."""
    resp = requests.post(
        f"{base_url.rstrip('/')}/generate_layout",
        json=payload,
        timeout=120,
    )
    resp.raise_for_status()
    return resp.json()


def generate_in_process(payload: dict) -> dict:
    """Run the copilot pipeline in-process and normalize the result shape."""
    from copilot.graph import run_copilot

    state = run_copilot(
        city=payload["city"],
        keywords=payload["keywords"],
        store_width_mm=payload["store_width_mm"],
        store_depth_mm=payload["store_depth_mm"],
    )
    return {
        "layout_plan": _to_dict(state.get("layout_plan")),
        "image_path": state.get("image_path", ""),
        "market_signals": _to_dict(state.get("market_signals")),
        "retrieved_context": state.get("retrieved_context", []),
        "errors": state.get("errors", []),
    }


# --------------------------------------------------------------------------- #
# App
# --------------------------------------------------------------------------- #
st.set_page_config(
    page_title="Adaptive Retail Layout Co-pilot",
    layout="wide",
)
st.title("Adaptive Retail Layout Co-pilot")
st.caption("Generate a compliant, locally-adapted store floor plan from live market signals.")

# --- Sidebar inputs --- #
with st.sidebar:
    st.header("Store brief")
    city = st.text_input("City", value="Surat")
    keywords_raw = st.text_area(
        "Keywords (comma or newline separated)",
        value="iPhone 15, Samsung Galaxy S24, gaming laptop",
    )
    store_width_mm = st.number_input(
        "Store width (mm)", min_value=1000, value=12000, step=500
    )
    store_depth_mm = st.number_input(
        "Store depth (mm)", min_value=1000, value=9000, step=500
    )

    st.header("Settings")
    mock = st.checkbox("Mock market data (offline)", value=True)
    # Reflect the toggle into the environment and reset cached settings so the
    # next pipeline run picks it up.
    os.environ["MARKET_MOCK"] = "1" if mock else "0"
    try:
        from copilot.config import get_settings

        get_settings.cache_clear()
    except Exception:  # noqa: BLE001 - config import is best-effort here
        pass

    api_base_url = st.text_input(
        "API base URL",
        value=os.environ.get("API_BASE_URL", "http://localhost:8000"),
    )

    generate = st.button("Generate Layout", type="primary")

# --- Generation + rendering --- #
if generate:
    payload = {
        "city": city,
        "keywords": parse_keywords(keywords_raw),
        "store_width_mm": float(store_width_mm),
        "store_depth_mm": float(store_depth_mm),
    }

    result: dict | None = None
    try:
        with st.spinner("Generating layout..."):
            try:
                # Prefer the running FastAPI service.
                result = generate_via_api(api_base_url, payload)
                st.info(f"Generated via FastAPI service at {api_base_url}.")
            except (requests.RequestException, ValueError) as api_err:
                # Connection error, timeout, non-200, or bad JSON -> fall back.
                st.info(
                    "API unavailable "
                    f"({api_err}); ran the pipeline in-process instead."
                )
                result = generate_in_process(payload)
    except Exception as exc:  # noqa: BLE001 - surface any failure to the user
        st.error(f"Layout generation failed: {exc}")
        result = None

    if result is not None:
        errors = result.get("errors", []) or []
        if errors:
            st.warning("Pipeline reported errors:\n" + "\n".join(f"- {e}" for e in errors))

        render_layout_image(result.get("image_path", ""))

        col_plan, col_market = st.columns([2, 1])
        with col_plan:
            render_layout_plan(_to_dict(result.get("layout_plan")))
        with col_market:
            render_market_signals(_to_dict(result.get("market_signals")))

        # Raw data for debugging / traceability.
        retrieved = result.get("retrieved_context", []) or []
        if retrieved:
            with st.expander("Retrieved context (RAG)"):
                st.json(retrieved)
        with st.expander("Raw response JSON"):
            st.json(result)
else:
    st.info("Set the store brief in the sidebar and click **Generate Layout**.")
