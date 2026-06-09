"""LangGraph state object that flows through the agent graph.

The state accumulates as it passes from the Market Analyst (adds
``market_signals``) to the Layout Strategist (adds ``retrieved_context`` and
``layout_plan``) and finally to the Draftsman (adds ``image_path``).
"""
from __future__ import annotations

from typing import TypedDict

from copilot.schemas import LayoutPlan, MarketSignals


class CopilotState(TypedDict, total=False):
    """Shared state for the Architect Copilot graph."""

    # --- Inputs ---
    city: str
    keywords: list[str]
    store_width_mm: float
    store_depth_mm: float

    # --- Market Analyst output ---
    market_signals: MarketSignals

    # --- Layout Strategist output ---
    retrieved_context: list[dict]  # [{text, source_document, score}, ...]
    layout_plan: LayoutPlan

    # --- Draftsman output ---
    image_path: str

    # --- Diagnostics ---
    errors: list[str]
