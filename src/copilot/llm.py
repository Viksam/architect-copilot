"""LLM provider with a real Vertex AI path and a deterministic mock fallback.

``get_llm()`` returns either a ``ChatVertexAI`` (Gemini 2.0 Flash) when Vertex is
configured, or a :class:`MockChatModel` that synthesizes a schema-valid
``LayoutPlan`` JSON so the whole graph runs offline with no credentials.

Both objects expose ``.invoke(prompt: str)`` returning a message whose
``.content`` is a string, matching the LangChain chat-model contract the Layout
Strategist relies on.
"""
from __future__ import annotations

import re

from langchain_core.messages import AIMessage

from copilot.config import get_settings
from copilot.schemas import Fixture, LayoutPlan, Zone


def get_llm():
    """Return the configured chat model (real Vertex or deterministic mock)."""
    settings = get_settings()
    if settings.use_vertex:
        from langchain_google_vertexai import ChatVertexAI

        return ChatVertexAI(
            model_name=settings.gemini_model,
            project=settings.gcp_project,
            location=settings.gcp_location,
            temperature=0.2,
        )
    return MockChatModel()


class MockChatModel:
    """Offline stand-in for the Gemini chat model.

    It does not call any network. It parses the store dimensions and featured
    keywords out of the rendered prompt and returns a best-practice
    ``LayoutPlan`` JSON string, so downstream parsing and rendering exercise the
    real code paths.
    """

    def invoke(self, prompt) -> AIMessage:
        text = prompt if isinstance(prompt, str) else str(prompt)
        width, depth = _parse_dimensions(text)
        keywords = _parse_keywords(text)
        city = _parse_city(text)
        plan = build_mock_layout(width, depth, keywords, city)
        return AIMessage(content=plan.model_dump_json())


# --------------------------------------------------------------------------- #
# Deterministic mock layout generation
# --------------------------------------------------------------------------- #
def _clamp(value: float, low: float, high: float) -> float:
    """Constrain ``value`` to the inclusive ``[low, high]`` range."""
    return max(low, min(high, value))


def _zone_fixture(
    code: str,
    name: str,
    zx: float,
    zy: float,
    zw: float,
    zh: float,
    fw: float = 600.0,
    fh: float = 600.0,
) -> Fixture:
    """Place a fixture centered inside the zone rectangle ``(zx, zy, zw, zh)``."""
    return Fixture(
        code=code,
        name=name,
        x=round(zx + (zw - fw) / 2.0),
        y=round(zy + (zh - fh) / 2.0),
        w=fw,
        h=fh,
    )


def build_mock_layout(
    width: float, depth: float, keywords: list[str], city: str
) -> LayoutPlan:
    """Build a compliant, best-practice conceptual layout for the given store.

    The floor is partitioned into a clean, non-overlapping grid (no zone
    rectangles overlap and there are no gaps): a full-width Decompression Zone
    across the front, a full-width Rear Anchor & Service Desk across the back,
    and a central band split into three columns — a left merchandising column
    (Checkout on the exit path with the Experience Zone above it), a central
    accessible Circulation Path, and a right-hand Power Wall featuring the top
    local keyword.
    """
    featured = keywords[0] if keywords else "featured electronics"

    # Full-width front and rear bands (3-5 m each, clamped to sane bounds).
    dz_h = _clamp(round(depth * 0.20), 1500.0, 4000.0)  # front decompression
    rear_h = _clamp(round(depth * 0.20), 1500.0, 4000.0)  # rear anchor
    mid_y0 = dz_h
    mid_y1 = depth - rear_h
    mid_h = max(mid_y1 - mid_y0, 1.0)

    # Central counter-clockwise circulation aisle, >= 2000 mm (accessible).
    aisle_w = max(2000.0, round(width * 0.18))
    aisle_x0 = round((width - aisle_w) / 2.0)
    aisle_x1 = aisle_x0 + aisle_w

    left_w = aisle_x0  # left merchandising column (0 .. aisle_x0)
    right_x0 = aisle_x1
    right_w = width - right_x0  # right merchandising column (aisle_x1 .. width)

    # Left column: Checkout near the front/exit path, Experience Zone above it.
    checkout_h = round(mid_h * 0.30)
    exp_y0 = mid_y0 + checkout_h
    exp_h = mid_y1 - exp_y0

    zones = [
        Zone(
            name="Decompression Zone",
            purpose="Open, uncluttered entry (3-5 m) for sensory transition",
            x=0, y=0, w=width, h=dz_h,
        ),
        Zone(
            name="Checkout",
            purpose="Frictionless checkout on the natural exit path (left of entry)",
            x=0, y=mid_y0, w=left_w, h=checkout_h,
        ),
        Zone(
            name="Experience Zone",
            purpose="Hands-on demo area for high-interest categories",
            x=0, y=exp_y0, w=left_w, h=exp_h,
            fixtures=[
                _zone_fixture(
                    "BRV-FX-IDT02", "Interactive Display Table",
                    0, exp_y0, left_w, exp_h,
                ),
            ],
        ),
        Zone(
            name="Primary Circulation Path",
            purpose="Counter-clockwise spine, >=2000 mm clear width (accessible)",
            x=aisle_x0, y=mid_y0, w=aisle_w, h=mid_h,
        ),
        Zone(
            name="Power Wall",
            purpose=f"Prime right-hand wall featuring {featured} (top local interest)",
            x=right_x0, y=mid_y0, w=right_w, h=mid_h,
            fixtures=[
                _zone_fixture(
                    "BRV-FX-HP03", "Hero Product Pedestal",
                    right_x0, mid_y0, right_w, mid_h,
                ),
            ],
        ),
        Zone(
            name="Rear Anchor & Service Desk",
            purpose="Destination at rear to pull traffic through the store",
            x=0, y=mid_y1, w=width, h=rear_h,
            fixtures=[
                _zone_fixture(
                    "BRV-FX-GD01", "Consultation Pod",
                    0, mid_y1, width, rear_h,
                ),
            ],
        ),
    ]

    compliance_notes = [
        "Primary circulation path is >=2000 mm wide, satisfying NBC 2016 accessible "
        "route minimums (Building_Code).",
        "Decompression Zone keeps the first 3-5 m of the entrance step-free and "
        "unobstructed for barrier-free access (Building_Code, Best_Practices).",
        "Fixture placements use Blue Retail catalog codes within leased floor bounds "
        "(Fixture_Catalog, Leasing_Agreement).",
    ]
    rationale = (
        f"Layout adapted for {city}: the Power Wall and Experience Zone feature "
        f"{featured}, the highest local-interest category, to maximize prime-real-estate "
        "relevance. A counter-clockwise circulation loop with a rear anchor draws "
        "customers through the full assortment while keeping accessible clear widths."
    )
    return LayoutPlan(
        store_width_mm=width,
        store_depth_mm=depth,
        zones=zones,
        compliance_notes=compliance_notes,
        rationale=rationale,
    )


def _parse_dimensions(text: str) -> tuple[float, float]:
    """Extract store width/depth in mm from the prompt, with sane defaults."""
    m = re.search(r"([\d.]+)\s*mm\s*\(width[^)]*\)\s*[x×*]\s*([\d.]+)\s*mm", text, re.I)
    if m:
        return float(m.group(1)), float(m.group(2))
    nums = re.findall(r"([\d.]+)\s*mm", text)
    if len(nums) >= 2:
        return float(nums[0]), float(nums[1])
    return 12000.0, 9000.0


def _parse_keywords(text: str) -> list[str]:
    """Pull featured keywords out of the embedded market-signals JSON, if any."""
    found: list[str] = []
    for m in re.finditer(r'"keyword"\s*:\s*"([^"]+)"', text):
        kw = m.group(1)
        if kw not in found:
            found.append(kw)
    return found


def _parse_city(text: str) -> str:
    """Extract the target city from the prompt, defaulting to Surat."""
    m = re.search(r"Target city:\s*\*?\*?\s*([A-Za-z .'-]+)", text)
    if m:
        return m.group(1).strip().splitlines()[0].strip(" *")
    return "Surat"
