"""Tests for the Market Analyst agent. Must pass fully offline (mock mode)."""
from __future__ import annotations

import copilot.config
from copilot.agents.market_analyst import market_analyst_node, run_market_analyst
from copilot.schemas import KeywordSignal, MarketSignals


def test_run_market_analyst_mock() -> None:
    """Mock mode yields a populated MarketSignals without any network call."""
    signals = run_market_analyst(mock=True)

    assert isinstance(signals, MarketSignals)
    assert signals.interest_over_time_national, "national interest must be non-empty"
    assert signals.interest_over_time_state, "state interest must be non-empty"
    assert all(
        isinstance(s, KeywordSignal) for s in signals.interest_over_time_national
    )
    assert all(
        isinstance(s, KeywordSignal) for s in signals.interest_over_time_state
    )
    assert signals.market.city_proxy == "Surat"


def test_market_analyst_node(monkeypatch) -> None:
    """Node returns a MarketSignals; forced into mock mode via env + cache clear."""
    monkeypatch.setenv("MARKET_MOCK", "1")
    copilot.config.get_settings.cache_clear()
    try:
        result = market_analyst_node({"city": "Surat", "keywords": ["iPhone 15"]})
    finally:
        copilot.config.get_settings.cache_clear()

    assert "market_signals" in result
    assert isinstance(result["market_signals"], MarketSignals)
    assert result["market_signals"].market.city_proxy == "Surat"
    assert "errors" not in result
