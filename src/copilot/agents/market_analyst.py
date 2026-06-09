"""Market Analyst agent — near real-time product interest via Google Trends.

Ported from the ``Market_Analyst_Google_Trends`` prototype notebook into a pure
LangGraph node. Fetches interest-over-time (national + state proxy) and related
queries using ``pytrends`` when available, and transparently falls back to
synthetic mock data when offline, when ``pytrends`` is missing, or when
``settings.market_mock`` is set. The node never raises: any network/pytrends
failure degrades to mock data so the graph can proceed.

The output is always a :class:`~copilot.schemas.MarketSignals` instance.
"""
from __future__ import annotations

import random
import time
from datetime import datetime, timezone
from typing import Any

import numpy as np
import pandas as pd

from copilot.config import get_settings
from copilot.schemas import KeywordSignal, Market, MarketSignals, RelatedQuery
from copilot.state import CopilotState

# Try to import pytrends; if unavailable/offline we rely on MOCK mode.
try:  # pragma: no cover - import guard
    from pytrends.request import TrendReq

    PYTRENDS_AVAILABLE = True
except Exception:  # pragma: no cover - pytrends optional
    TrendReq = None  # type: ignore[assignment,misc]
    PYTRENDS_AVAILABLE = False


# --------------------------------------------------------------------------- #
# Module-level defaults
# --------------------------------------------------------------------------- #
DEFAULT_KEYWORDS: list[str] = [
    "iPhone 15",
    "Samsung Galaxy S24",
    "noise cancelling headphones",
    "gaming laptop",
]
GEO = "IN"            # Country
SUB_GEO = "IN-GJ"     # State (Gujarat) — proxies interest for the Surat region
TIMEFRAME = "now 7-d"  # Last 7 days
GPROP = "froogle"     # Google Shopping vertical


# --------------------------------------------------------------------------- #
# Mock data helpers (offline-friendly)
# --------------------------------------------------------------------------- #
def _mock_interest_over_time(
    keywords: list[str], periods: int = 168, freq: str = "h"
) -> pd.DataFrame:
    """Build a synthetic interest-over-time frame with a seasonal signal."""
    idx = pd.date_range(
        end=pd.Timestamp.now().floor("h"), periods=periods, freq=freq
    )
    data: dict[str, pd.Series] = {}
    for kw in keywords:
        base = random.randint(20, 60)
        noise = pd.Series(
            [random.randint(-5, 5) for _ in range(periods)], index=idx
        ).cumsum()
        season = pd.Series(
            [max(0, int(15 * abs(np.sin(i / 10)))) for i in range(periods)],
            index=idx,
        )  # simple synthetic seasonality
        series = pd.Series(base, index=idx) + noise + season
        series = series.clip(lower=0)
        data[kw] = series
    df = pd.DataFrame(data)
    df.index.name = "datetime"
    return df


def _mock_related_queries(keywords: list[str]) -> dict[str, dict[str, pd.DataFrame]]:
    """Build synthetic ``related_queries`` output keyed by seed keyword."""
    mock: dict[str, dict[str, pd.DataFrame]] = {}
    for kw in keywords:
        mock[kw] = {
            "top": pd.DataFrame(
                {
                    "query": [
                        f"{kw} price",
                        f"{kw} review",
                        f"{kw} specs",
                        f"best alternative to {kw}",
                    ],
                    "value": [100, 85, 77, 64],
                }
            ),
            "rising": pd.DataFrame(
                {
                    "query": [
                        f"{kw} discount",
                        f"{kw} exchange offer",
                        f"{kw} vs competitor",
                    ],
                    "value": [800, 540, 420],
                }
            ),
        }
    return mock


def _mock_realtime_trends() -> pd.DataFrame:
    """Build a synthetic realtime trending-searches frame."""
    return pd.DataFrame(
        {
            "title": [
                "Festive sale electronics",
                "iPhone 16 rumors",
                "Noise ANC Pro 2",
                "OLED TV deals",
            ],
            "entity_names": [["sale"], ["iphone"], ["headphones"], ["tv"]],
            "traffic": [100000, 82000, 45000, 39000],
        }
    )


# --------------------------------------------------------------------------- #
# Google Trends client + fetchers
# --------------------------------------------------------------------------- #
def make_trends_client(mock: bool = False) -> Any | None:
    """Return a configured ``TrendReq`` client, or ``None`` in mock mode."""
    if mock or not PYTRENDS_AVAILABLE:
        return None
    return TrendReq(hl="en-US", tz=330)  # IST timezone offset (+5:30)


def fetch_interest_over_time(
    client: Any | None,
    keywords: list[str],
    geo: str,
    timeframe: str,
    gprop: str,
    mock: bool = False,
) -> pd.DataFrame:
    """Fetch national interest-over-time, falling back to mock data."""
    if mock or client is None:
        df = _mock_interest_over_time(keywords, periods=7 * 24, freq="h")
        df["isPartial"] = False
        return df
    client.build_payload(kw_list=keywords, timeframe=timeframe, geo=geo, gprop=gprop)
    return client.interest_over_time()


def fetch_state_interest(
    client: Any | None,
    keywords: list[str],
    sub_geo: str,
    timeframe: str,
    gprop: str,
    mock: bool = False,
) -> pd.DataFrame:
    """Fetch state-level (Surat proxy) interest-over-time."""
    if mock or client is None:
        df = _mock_interest_over_time(keywords, periods=7 * 24, freq="h")
        df["isPartial"] = False
        return df
    client.build_payload(
        kw_list=keywords, timeframe=timeframe, geo=sub_geo, gprop=gprop
    )
    return client.interest_over_time()


def fetch_related_queries(
    client: Any | None,
    keywords: list[str],
    geo: str,
    timeframe: str,
    gprop: str,
    mock: bool = False,
) -> dict[str, dict[str, pd.DataFrame]]:
    """Fetch related queries per keyword, falling back to mock data."""
    if mock or client is None:
        return _mock_related_queries(keywords)
    client.build_payload(kw_list=keywords, timeframe=timeframe, geo=geo, gprop=gprop)
    return client.related_queries()


# --------------------------------------------------------------------------- #
# Packaging
# --------------------------------------------------------------------------- #
def _rank_keywords(df: pd.DataFrame, window: int = -48) -> list[KeywordSignal]:
    """Rank keywords by mean interest over the most recent ``window`` rows."""
    if df is None or df.empty:
        return []
    sub = df.iloc[window:] if len(df) + window > 0 else df
    sub = sub.drop(
        columns=[c for c in sub.columns if c == "isPartial"], errors="ignore"
    )
    # Keep only numeric columns to be safe against stray frame shapes.
    sub = sub.select_dtypes(include="number")
    means = sub.mean().sort_values(ascending=False)
    return [KeywordSignal(keyword=str(k), score=float(v)) for k, v in means.items()]


def _flatten_related_queries(
    rq: dict[str, dict[str, pd.DataFrame]], limit: int = 50
) -> list[RelatedQuery]:
    """Flatten the ``top`` related queries into a sorted ``RelatedQuery`` list."""
    rows: list[dict[str, Any]] = []
    for kw, parts in rq.items():
        top_df = parts.get("top")
        if isinstance(top_df, pd.DataFrame):
            for _, r in top_df.iterrows():
                rows.append(
                    {"keyword": kw, "query": r["query"], "value": int(r["value"])}
                )
    if not rows:
        return []
    rq_top_df = (
        pd.DataFrame(rows)
        .sort_values(["keyword", "value"], ascending=[True, False])
        .reset_index(drop=True)
        .head(limit)
    )
    return [
        RelatedQuery(
            keyword=str(r["keyword"]), query=str(r["query"]), value=int(r["value"])
        )
        for _, r in rq_top_df.iterrows()
    ]


def package_signals(
    iot_df: pd.DataFrame,
    state_df: pd.DataFrame,
    rq: dict[str, dict[str, pd.DataFrame]],
    city_hint: str = "Surat",
    state_code: str = SUB_GEO,
    country: str = GEO,
) -> MarketSignals:
    """Assemble fetched frames into a :class:`MarketSignals` instance."""
    return MarketSignals(
        as_of=datetime.now(timezone.utc).isoformat(),
        market=Market(country=country, state=state_code, city_proxy=city_hint),
        interest_over_time_national=_rank_keywords(iot_df),
        interest_over_time_state=_rank_keywords(state_df),
        related_queries_top=_flatten_related_queries(rq),
    )


# --------------------------------------------------------------------------- #
# Entry points
# --------------------------------------------------------------------------- #
def _fetch_live_signals(
    keywords: list[str],
    geo: str,
    sub_geo: str,
    timeframe: str,
    gprop: str,
    pause: float = 2.0,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, dict[str, pd.DataFrame]]]:
    """Fetch all three live Trends payloads, spacing requests to avoid 429s.

    Raises on any pytrends/network failure so the caller can retry or fall back.
    """
    client = make_trends_client(mock=False)
    iot_df = fetch_interest_over_time(client, keywords, geo, timeframe, gprop)
    time.sleep(pause)
    state_df = fetch_state_interest(client, keywords, sub_geo, timeframe, gprop)
    time.sleep(pause)
    rq = fetch_related_queries(client, keywords, geo, timeframe, gprop)
    return iot_df, state_df, rq


def run_market_analyst(
    keywords: list[str] | None = None,
    geo: str = GEO,
    sub_geo: str = SUB_GEO,
    timeframe: str = TIMEFRAME,
    gprop: str = GPROP,
    city: str = "Surat",
    mock: bool | None = None,
    retries: int = 4,
    backoff_base: float = 6.0,
) -> MarketSignals:
    """Fetch and package market signals as a :class:`MarketSignals`.

    Resolves ``mock`` from settings when ``None``. Live Google Trends requests
    are retried with exponential backoff (Google rate-limits with HTTP 429),
    spacing the three payloads apart; only after exhausting ``retries`` do we
    degrade gracefully to synthetic mock data rather than raising.
    """
    keywords = keywords or DEFAULT_KEYWORDS
    if mock is None:
        mock = get_settings().market_mock or not PYTRENDS_AVAILABLE

    iot_df = state_df = None
    rq: dict[str, dict[str, pd.DataFrame]] | None = None

    if not mock:
        for attempt in range(max(1, retries)):
            try:
                iot_df, state_df, rq = _fetch_live_signals(
                    keywords, geo, sub_geo, timeframe, gprop
                )
                break
            except Exception:
                # Transient failure (often a 429). Back off and retry; on the
                # final attempt, fall through to the mock path below.
                if attempt < retries - 1:
                    time.sleep(backoff_base * (2**attempt))
                else:
                    mock = True

    if mock or iot_df is None or state_df is None or rq is None:
        iot_df = fetch_interest_over_time(
            None, keywords, geo, timeframe, gprop, mock=True
        )
        state_df = fetch_state_interest(
            None, keywords, sub_geo, timeframe, gprop, mock=True
        )
        rq = fetch_related_queries(None, keywords, geo, timeframe, gprop, mock=True)

    return package_signals(
        iot_df, state_df, rq, city_hint=city, state_code=sub_geo, country=geo
    )


def market_analyst_node(state: CopilotState) -> dict[str, Any]:
    """LangGraph node: read ``city``/``keywords``, write ``market_signals``.

    Always returns a ``MarketSignals`` (possibly empty on hard failure) so the
    graph proceeds; failures are appended to an ``errors`` list.
    """
    city = state.get("city") or "Surat"
    keywords = state.get("keywords") or DEFAULT_KEYWORDS
    try:
        signals = run_market_analyst(keywords=keywords, city=city)
        return {"market_signals": signals}
    except Exception as exc:  # pragma: no cover - defensive guard
        return {
            "market_signals": MarketSignals(market=Market(city_proxy=city)),
            "errors": [f"market_analyst: {exc}"],
        }
