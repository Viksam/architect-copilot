"""LangGraph assembly for the Architect Copilot.

Wires the three agents in series — Market Analyst → Layout Strategist → AI
Draftsman — and exposes ``run_copilot`` which invokes the compiled graph inside
a local MLflow run for full observability.
"""
from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from copilot.agents.draftsman import draftsman_node
from copilot.agents.layout_strategist import layout_strategist_node
from copilot.agents.market_analyst import market_analyst_node
from copilot.observability import track_run
from copilot.state import CopilotState

# Default store footprint (mm) when the caller does not specify one.
DEFAULT_WIDTH_MM = 12000.0
DEFAULT_DEPTH_MM = 9000.0


def build_graph():
    """Build and compile the copilot ``StateGraph``."""
    builder = StateGraph(CopilotState)
    builder.add_node("market_analyst", market_analyst_node)
    builder.add_node("layout_strategist", layout_strategist_node)
    builder.add_node("draftsman", draftsman_node)

    builder.add_edge(START, "market_analyst")
    builder.add_edge("market_analyst", "layout_strategist")
    builder.add_edge("layout_strategist", "draftsman")
    builder.add_edge("draftsman", END)

    return builder.compile()


# Compile once at import; the graph is stateless and reusable across calls.
_GRAPH = build_graph()


def run_copilot(
    city: str = "Surat",
    keywords: list[str] | None = None,
    store_width_mm: float = DEFAULT_WIDTH_MM,
    store_depth_mm: float = DEFAULT_DEPTH_MM,
) -> CopilotState:
    """Run the full copilot pipeline for one store and return the final state.

    The invocation is traced as a local MLflow run (params, metrics, artifacts).
    """
    initial: CopilotState = {
        "city": city,
        "keywords": keywords or [],
        "store_width_mm": store_width_mm,
        "store_depth_mm": store_depth_mm,
    }
    with track_run(dict(initial)) as run:
        final_state = _GRAPH.invoke(initial)
        run.log_result(final_state)
    return final_state
