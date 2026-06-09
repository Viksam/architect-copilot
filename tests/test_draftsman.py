"""Tests for the AI Draftsman renderer and graph node (headless/Agg)."""
from __future__ import annotations

from pathlib import Path

from copilot.agents.draftsman import draftsman_node, render_layout
from copilot.schemas import Fixture, LayoutPlan, Zone


def _sample_plan() -> LayoutPlan:
    """Build a small two-zone plan with a couple of fixtures."""
    return LayoutPlan(
        store_width_mm=10000.0,
        store_depth_mm=8000.0,
        zones=[
            Zone(
                name="Decompression Zone",
                purpose="Soft entry transition",
                x=0.0,
                y=6000.0,
                w=10000.0,
                h=2000.0,
                fixtures=[
                    Fixture(code="BRV-FX-HP03", name="Hero Plinth", x=4500.0, y=6500.0)
                ],
            ),
            Zone(
                name="Power Wall",
                purpose="High-margin feature display",
                x=0.0,
                y=0.0,
                w=4000.0,
                h=6000.0,
                fixtures=[
                    Fixture(code="BRV-FX-GD01", name="Gondola", x=500.0, y=2000.0)
                ],
            ),
        ],
        compliance_notes=["Aisle clearance maintained"],
        rationale="Conceptual test layout",
    )


def test_render_layout_writes_png(tmp_path: Path) -> None:
    out = tmp_path / "layout.png"
    returned = render_layout(_sample_plan(), out_path=out)

    assert returned == str(out)
    assert out.exists()
    data = out.read_bytes()
    assert len(data) > 1000
    assert data.startswith(b"\x89PNG")


def test_draftsman_node() -> None:
    result = draftsman_node({"layout_plan": _sample_plan()})

    assert "image_path" in result
    assert Path(result["image_path"]).exists()


def test_draftsman_node_missing_plan() -> None:
    result = draftsman_node({})

    assert "image_path" not in result
    assert "errors" in result and result["errors"]
