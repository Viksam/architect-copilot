"""Compliance-focused end-to-end test.

The capstone requires evaluating that generated layouts adhere to the
constraints carried in the source documents — especially the National Building
Code accessibility chapter and the Surat leasing agreement. This test runs the
full graph offline and asserts the resulting ``LayoutPlan`` is internally
consistent (zones within bounds, fixtures within zones, no overlaps, accessible
circulation width) and records its compliance reasoning with source-document
attribution. Mirrors the offline harness in ``test_graph_e2e.py``.
"""
from __future__ import annotations

import os
import tempfile

# Fully offline execution must be configured BEFORE importing any copilot module.
# Force the mock LLM/embeddings (USE_VERTEX=0 overrides any GCP_PROJECT picked up
# from a local .env) so the compliance assertions are deterministic and run with
# no credentials or network — these checks validate the layout *contract* the
# prompt instructs the real Layout Strategist to honor.
os.environ["MARKET_MOCK"] = "1"
os.environ["USE_VERTEX"] = "0"
_TMP_MLFLOW = tempfile.mkdtemp(prefix="mlruns_compliance_")
os.environ["MLFLOW_TRACKING_URI"] = _TMP_MLFLOW

from copilot.config import get_settings  # noqa: E402

get_settings.cache_clear()

from copilot.graph import run_copilot  # noqa: E402
from copilot.schemas import LayoutPlan  # noqa: E402

# NBC 2016 accessible clear-width minimum the Layout Strategist prompt enforces
# for the primary circulation path (prompts/layout_strategist_v1.md, rule 2).
_MIN_CIRCULATION_MM = 2000.0
_EPS = 1e-6


def _overlap_area(a, b) -> float:
    """Area of the interior intersection of two zone rectangles (0 if they only
    share an edge)."""
    dx = min(a.x + a.w, b.x + b.w) - max(a.x, b.x)
    dy = min(a.y + a.h, b.y + b.h) - max(a.y, b.y)
    return dx * dy if dx > 0 and dy > 0 else 0.0


def _plan() -> LayoutPlan:
    result = run_copilot("Surat", ["iPhone 15", "gaming laptop"], 12000, 9000)
    plan = result["layout_plan"]
    assert isinstance(plan, LayoutPlan)
    return plan


def test_compliance_notes_cite_source_documents() -> None:
    """The plan records how it satisfies code/leasing rules, with attribution."""
    plan = _plan()
    assert plan.compliance_notes, "expected non-empty compliance_notes"
    blob = " ".join(plan.compliance_notes)
    # Constraint traceability: notes must reference the governing documents.
    assert "Building_Code" in blob, "compliance notes should cite the Building Code"
    assert "Leasing_Agreement" in blob, "compliance notes should cite the Leasing Agreement"


def test_zones_fit_within_store_bounds() -> None:
    """Every zone rectangle lies fully inside the store footprint (prompt rule 5)."""
    plan = _plan()
    for z in plan.zones:
        assert z.x >= -_EPS and z.y >= -_EPS, f"zone '{z.name}' starts outside the store"
        assert z.x + z.w <= plan.store_width_mm + _EPS, f"zone '{z.name}' exceeds store width"
        assert z.y + z.h <= plan.store_depth_mm + _EPS, f"zone '{z.name}' exceeds store depth"


def test_fixtures_within_their_zone() -> None:
    """Each fixture sits within the bounds of its parent zone (prompt rule 4)."""
    plan = _plan()
    for z in plan.zones:
        for f in z.fixtures:
            assert f.x >= z.x - _EPS and f.y >= z.y - _EPS, (
                f"fixture '{f.code}' starts outside zone '{z.name}'"
            )
            assert f.x + f.w <= z.x + z.w + _EPS, (
                f"fixture '{f.code}' exceeds zone '{z.name}' width"
            )
            assert f.y + f.h <= z.y + z.h + _EPS, (
                f"fixture '{f.code}' exceeds zone '{z.name}' depth"
            )


def test_zones_do_not_overlap() -> None:
    """Zone rectangles partition the floor without overlapping interiors."""
    zones = _plan().zones
    for i in range(len(zones)):
        for j in range(i + 1, len(zones)):
            assert _overlap_area(zones[i], zones[j]) == 0.0, (
                f"zones '{zones[i].name}' and '{zones[j].name}' overlap"
            )


def test_accessible_circulation_width() -> None:
    """A circulation zone provides the >=2000 mm accessible clear width."""
    plan = _plan()
    circulation = [z for z in plan.zones if "circulation" in z.name.lower()]
    assert circulation, "expected a primary circulation zone"
    assert max(z.w for z in circulation) >= _MIN_CIRCULATION_MM - _EPS, (
        "circulation path is narrower than the 2000 mm accessible minimum"
    )
