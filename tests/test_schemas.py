"""Tests for the shared pydantic data contracts."""
from __future__ import annotations

from copilot.schemas import (
    Fixture,
    KeywordSignal,
    LayoutPlan,
    MarketSignals,
    Zone,
)


def test_layout_plan_roundtrip() -> None:
    plan = LayoutPlan(
        store_width_mm=12000.0,
        store_depth_mm=9000.0,
        zones=[
            Zone(
                name="Power Wall",
                purpose="High-margin feature display",
                x=0.0,
                y=0.0,
                w=4000.0,
                h=3000.0,
                fixtures=[
                    Fixture(code="BRV-FX-HP03", name="Hero Plinth", x=500.0, y=500.0)
                ],
            )
        ],
        compliance_notes=["Egress preserved"],
        rationale="Adapts to local demand",
    )

    # Dict round-trip.
    reloaded = LayoutPlan.model_validate(plan.model_dump())
    assert reloaded == plan

    # JSON round-trip.
    reloaded_json = LayoutPlan.model_validate_json(plan.model_dump_json())
    assert reloaded_json.store_width_mm == plan.store_width_mm
    assert reloaded_json.store_depth_mm == plan.store_depth_mm
    assert len(reloaded_json.zones) == 1
    zone = reloaded_json.zones[0]
    assert zone.name == "Power Wall"
    assert zone.fixtures[0].code == "BRV-FX-HP03"


def test_market_signals_top_keywords() -> None:
    signals = MarketSignals(
        interest_over_time_state=[
            KeywordSignal(keyword="ethnic wear", score=92.0),
            KeywordSignal(keyword="silk saree", score=80.0),
            KeywordSignal(keyword="lehenga", score=65.0),
        ]
    )

    assert signals.top_keywords(2) == ["ethnic wear", "silk saree"]
