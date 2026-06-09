"""AI Draftsman — renders a :class:`LayoutPlan` to a 2D PNG floor plan.

This agent is the visualization terminus of the graph: it reads the
``layout_plan`` produced by the Layout Strategist and emits an ``image_path``
pointing at a matplotlib-rendered conceptual floor plan. The Agg backend is
forced so rendering works headless/offline.
"""
from __future__ import annotations

import textwrap

import matplotlib

matplotlib.use("Agg")  # non-interactive backend; must precede pyplot import

from datetime import datetime, timezone
from pathlib import Path

import matplotlib.patches as mpatches
import matplotlib.pyplot as plt

from copilot.config import get_settings
from copilot.schemas import LayoutPlan
from copilot.state import CopilotState

# A pleasant, high-contrast palette cycled across zones.
_ZONE_PALETTE: list[str] = [
    "#4C72B0",
    "#DD8452",
    "#55A868",
    "#C44E52",
    "#8172B3",
    "#937860",
    "#DA8BC3",
    "#8C8C8C",
    "#CCB974",
    "#64B5CD",
]

# Figure geometry. The plot area excludes the right-hand legend column, so we
# estimate roughly 70% of the figure width is usable for the floor plan.
_FIG_W_IN = 14.0
_FIG_H_IN = 9.0
_PLOT_FRAC = 0.70


def _wrap_to_box(
    text: str, box_w_mm: float, store_w_mm: float, fontsize: float
) -> str:
    """Hard-wrap ``text`` so each line fits inside a box ``box_w_mm`` wide.

    Estimates how many characters fit on one line of the given ``fontsize``
    within the on-figure pixel width of the box, then wraps with ``textwrap``.
    This keeps labels inside their zone rectangle instead of letting matplotlib
    spill them across the whole figure.
    """
    plot_w_pts = _FIG_W_IN * 72.0 * _PLOT_FRAC
    box_w_pts = (max(box_w_mm, 1.0) / max(store_w_mm, 1.0)) * plot_w_pts
    char_w_pts = 0.58 * fontsize  # average glyph advance ≈ 0.58 em
    max_chars = max(6, int(box_w_pts / char_w_pts))
    return textwrap.fill(text.strip(), width=max_chars)


def render_layout(plan: LayoutPlan, out_path: str | Path | None = None) -> str:
    """Render ``plan`` to a PNG floor plan and return the saved path.

    Draws the store outline, each zone as a semi-transparent colored
    rectangle with a top-anchored label and wrapped purpose text (both clipped
    to the zone box so they never spill across the figure), and each fixture as
    a small marker. When ``out_path`` is ``None`` a timestamped file is written
    into the configured artifact directory.
    """
    if out_path is None:
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
        out_path = get_settings().artifact_path / f"layout_{ts}.png"

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    fig, ax = plt.subplots(figsize=(_FIG_W_IN, _FIG_H_IN))

    store_w = max(plan.store_width_mm, 1.0)
    store_d = max(plan.store_depth_mm, 1.0)
    pad = 0.012 * store_d  # vertical breathing room inside each zone

    # Store outline.
    ax.add_patch(
        mpatches.Rectangle(
            (0, 0),
            plan.store_width_mm,
            plan.store_depth_mm,
            fill=False,
            edgecolor="black",
            linewidth=2.0,
        )
    )

    legend_handles: list[mpatches.Patch] = []
    for i, zone in enumerate(plan.zones):
        color = _ZONE_PALETTE[i % len(_ZONE_PALETTE)]

        rect = mpatches.Rectangle(
            (zone.x, zone.y),
            zone.w,
            zone.h,
            facecolor=color,
            edgecolor=color,
            alpha=0.35,
            linewidth=1.5,
        )
        ax.add_patch(rect)
        legend_handles.append(mpatches.Patch(color=color, alpha=0.5, label=zone.name))

        cx = zone.x + zone.w / 2.0
        top_y = zone.y + zone.h - pad

        # Fixtures within the zone. Drawn before the zone text so the labels
        # always render legibly on top of the fixture markers.
        for fixture in zone.fixtures:
            ax.add_patch(
                mpatches.Rectangle(
                    (fixture.x, fixture.y),
                    fixture.w,
                    fixture.h,
                    facecolor="white",
                    edgecolor="black",
                    alpha=0.9,
                    linewidth=0.8,
                )
            )
            # Label below the marker so stacked fixtures stay legible, clipped
            # to the zone box.
            label = ax.text(
                fixture.x + fixture.w / 2.0,
                fixture.y - 0.10 * fixture.h,
                fixture.code,
                ha="center",
                va="top",
                fontsize=5,
                color="black",
            )
            label.set_clip_path(rect)

        # Zone name, wrapped to the zone width and pinned to the top of the box
        # so the purpose can sit beneath it without overlapping. Every label is
        # clipped to its own rectangle so it can never spill across the figure.
        name_wrapped = _wrap_to_box(zone.name, zone.w, store_w, fontsize=9)
        name_txt = ax.text(
            cx,
            top_y,
            name_wrapped,
            ha="center",
            va="top",
            fontsize=9,
            fontweight="bold",
            color="black",
            bbox=dict(
                boxstyle="round,pad=0.25",
                facecolor="white",
                edgecolor="none",
                alpha=0.7,
            ),
        )
        name_txt.set_clip_path(rect)

        # Annotate purpose beneath the name when the zone is tall enough to hold
        # a readable amount of text. The start is offset by the actual number of
        # name lines (so it never collides with a wrapped, multi-line name), and
        # the line count is capped to the free space above any fixture marker so
        # text and markers never overlap. A translucent backing keeps it legible.
        if zone.purpose and zone.h > 0.10 * store_d:
            name_lines = name_wrapped.count("\n") + 1
            name_line_h = 0.023 * store_d  # approx data height of one 9pt line
            purpose_line_h = 0.019 * store_d  # approx data height of one 6.5pt line
            purpose_start = top_y - name_lines * name_line_h - 0.004 * store_d

            # Lower bound for the text block: the zone floor, or just above the
            # topmost fixture in this zone if one is present.
            floor = zone.y + 0.015 * store_d
            if zone.fixtures:
                fixture_top = max(f.y + f.h for f in zone.fixtures)
                floor = max(floor, fixture_top + 0.008 * store_d)

            avail = purpose_start - floor
            if avail >= 0.8 * purpose_line_h:
                max_lines = max(1, int(avail / purpose_line_h))
                wrapped = _wrap_to_box(zone.purpose, zone.w, store_w, fontsize=6.5)
                lines = wrapped.split("\n")
                if len(lines) > max_lines:
                    lines = lines[:max_lines]
                    lines[-1] = lines[-1].rstrip(" .,") + "…"
                purpose_txt = ax.text(
                    cx,
                    purpose_start,
                    "\n".join(lines),
                    ha="center",
                    va="top",
                    fontsize=6.5,
                    color="#333333",
                    bbox=dict(
                        boxstyle="round,pad=0.2",
                        facecolor="white",
                        edgecolor="none",
                        alpha=0.6,
                    ),
                )
                purpose_txt.set_clip_path(rect)

    ax.set_xlim(-0.05 * plan.store_width_mm, 1.05 * plan.store_width_mm)
    ax.set_ylim(-0.05 * plan.store_depth_mm, 1.05 * plan.store_depth_mm)
    ax.set_aspect("equal", adjustable="box")
    ax.set_xlabel("Width (mm)")
    ax.set_ylabel("Depth (mm)")
    ax.set_title(f"Conceptual Layout — {len(plan.zones)} zones")

    if legend_handles:
        ax.legend(
            handles=legend_handles,
            loc="upper left",
            bbox_to_anchor=(1.01, 1.0),
            fontsize=8,
            title="Zones",
        )

    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)

    return str(out_path)


def draftsman_node(state: CopilotState) -> dict:
    """Graph node: render ``state['layout_plan']`` and return ``image_path``.

    Skips gracefully with an ``errors`` entry when no layout plan is present.
    """
    plan = state.get("layout_plan")
    if plan is None:
        return {"errors": ["draftsman: no layout_plan in state; skipping render"]}

    image_path = render_layout(plan)
    return {"image_path": image_path}
