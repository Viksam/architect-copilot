"""Pydantic data contracts shared across all agents and the API.

These models are the single source of truth for the shapes that flow through
the LangGraph state. ``LayoutPlan`` is also the structured-output target the
Layout Strategist binds its LLM to via a LangChain Pydantic parser.
"""
from __future__ import annotations

from datetime import datetime, timezone

from pydantic import BaseModel, Field


# --------------------------------------------------------------------------- #
# Market Analyst output
# --------------------------------------------------------------------------- #
class KeywordSignal(BaseModel):
    """A single keyword ranked by interest score."""

    keyword: str
    score: float


class RelatedQuery(BaseModel):
    """A related/long-tail query discovered for a seed keyword."""

    keyword: str
    query: str
    value: int


class Market(BaseModel):
    """Geographic targeting for the market signals."""

    country: str = "IN"
    state: str = "IN-GJ"
    city_proxy: str = "Surat"


class MarketSignals(BaseModel):
    """Packaged real-time market signals handed to the Layout Strategist.

    Mirrors the ``package_signals`` output of the Market Analyst prototype.
    """

    as_of: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    market: Market = Field(default_factory=Market)
    interest_over_time_national: list[KeywordSignal] = Field(default_factory=list)
    interest_over_time_state: list[KeywordSignal] = Field(default_factory=list)
    related_queries_top: list[RelatedQuery] = Field(default_factory=list)

    def top_keywords(self, n: int = 5) -> list[str]:
        """Return the top-N state-level keywords (falls back to national)."""
        source = self.interest_over_time_state or self.interest_over_time_national
        return [s.keyword for s in source[:n]]


# --------------------------------------------------------------------------- #
# Layout Strategist output (also the Draftsman input)
# --------------------------------------------------------------------------- #
class Fixture(BaseModel):
    """A placed fixture from the Blue Retail catalog (e.g. ``BRV-FX-HP03``)."""

    code: str = Field(description="Fixture catalog code, e.g. BRV-FX-HP03")
    name: str = Field(description="Human-readable fixture name")
    x: float = Field(description="X position in mm, from store front-left origin")
    y: float = Field(description="Y position in mm, from store front-left origin")
    w: float = Field(default=600.0, description="Fixture width in mm")
    h: float = Field(default=600.0, description="Fixture depth in mm")


class Zone(BaseModel):
    """A rectangular functional zone within the store floor plan."""

    name: str = Field(description="Zone name, e.g. 'Decompression Zone'")
    purpose: str = Field(description="What the zone is for and why it is placed here")
    x: float = Field(description="X of zone bottom-left corner in mm")
    y: float = Field(description="Y of zone bottom-left corner in mm")
    w: float = Field(description="Zone width in mm")
    h: float = Field(description="Zone depth in mm")
    fixtures: list[Fixture] = Field(default_factory=list)


class LayoutPlan(BaseModel):
    """A compliant, locally-adapted conceptual store layout plan."""

    store_width_mm: float = Field(description="Total store width (X) in mm")
    store_depth_mm: float = Field(description="Total store depth (Y) in mm")
    zones: list[Zone] = Field(default_factory=list)
    compliance_notes: list[str] = Field(
        default_factory=list,
        description="How the plan satisfies building code / leasing / brand rules",
    )
    rationale: str = Field(
        default="",
        description="Narrative explaining the strategic, locally-adapted choices",
    )
