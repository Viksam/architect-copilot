"""FastAPI surface for the Adaptive Retail Layout Co-pilot.

Exposes a thin HTTP layer over :func:`copilot.graph.run_copilot`. The graph is
compiled once at import time inside ``copilot.graph``; this module simply maps
request bodies onto that call and serializes the resulting state.
"""
from __future__ import annotations

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from copilot.graph import run_copilot
from copilot.schemas import LayoutPlan, MarketSignals

app = FastAPI(title="Adaptive Retail Layout Co-pilot")


class GenerateLayoutRequest(BaseModel):
    """Inputs describing the store and market to plan for."""

    city: str = "Surat"
    keywords: list[str] = Field(default_factory=list)
    store_width_mm: float = 12000.0
    store_depth_mm: float = 9000.0


class GenerateLayoutResponse(BaseModel):
    """The generated layout plan plus its supporting artifacts."""

    layout_plan: LayoutPlan
    image_path: str
    market_signals: MarketSignals
    errors: list[str] = Field(default_factory=list)


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness probe."""
    return {"status": "ok"}


@app.post("/generate_layout", response_model=GenerateLayoutResponse)
def generate_layout(request: GenerateLayoutRequest) -> GenerateLayoutResponse:
    """Run the full copilot pipeline and return the resulting layout plan."""
    try:
        state = run_copilot(
            city=request.city,
            keywords=request.keywords,
            store_width_mm=request.store_width_mm,
            store_depth_mm=request.store_depth_mm,
        )
    except Exception as exc:  # noqa: BLE001 - surface any failure as HTTP 500
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return GenerateLayoutResponse(
        layout_plan=state["layout_plan"],
        image_path=state["image_path"],
        market_signals=state["market_signals"],
        errors=state.get("errors", []),
    )
