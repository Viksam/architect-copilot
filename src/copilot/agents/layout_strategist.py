"""Layout Strategist agent — the RAG core of the copilot.

Retrieves relevant chunks from all source documents in ChromaDB, renders the
versioned master prompt, and invokes the LLM with a Pydantic output parser to
produce a validated, compliant :class:`LayoutPlan`.
"""
from __future__ import annotations

import json
from pathlib import Path

from langchain_core.output_parsers import PydanticOutputParser

from copilot.config import get_settings
from copilot.llm import build_mock_layout, get_llm
from copilot.schemas import LayoutPlan, MarketSignals
from copilot.state import CopilotState
from copilot.vectorstore import query as vs_query

_PROMPT_PATH = (
    Path(__file__).resolve().parents[3] / "prompts" / "layout_strategist_v1.md"
)

# Retrieval queries spanning the source documents (brand, code, leasing, design).
_BASE_QUERY_TERMS = [
    "store layout zones decompression power wall circulation path checkout",
    "accessibility minimum clear width ramp aisle barrier free requirements",
    "leasing agreement constraints permitted use floor area restrictions",
    "fixture catalog dimensions display pedestal interactive table",
]


def retrieve_context(city: str, keywords: list[str], k: int = 4) -> list[dict]:
    """Query ChromaDB across source documents for layout-relevant context.

    Returns a flat list of ``{text, source_document, score}`` dicts. Missing or
    empty indexes degrade to an empty list (the LLM/mock still produces a plan).
    """
    kw = ", ".join(keywords[:5]) if keywords else "consumer electronics"
    queries = [f"{city} {kw} retail store layout strategy"] + _BASE_QUERY_TERMS
    seen: set[str] = set()
    results: list[dict] = []
    for q in queries:
        try:
            hits = vs_query(q, k=k)
        except Exception:
            hits = []
        for h in hits:
            key = (h.get("text") or "")[:120]
            if key and key not in seen:
                seen.add(key)
                results.append(h)
    return results


def _format_context(context: list[dict], limit: int = 12, max_chars: int = 700) -> str:
    """Render retrieved chunks into a compact, source-attributed block."""
    if not context:
        return "(no reference context retrieved — apply standard best practices)"
    lines = []
    for h in context[:limit]:
        src = h.get("source_document", "unknown")
        text = (h.get("text") or "").strip().replace("\n", " ")
        if len(text) > max_chars:
            text = text[:max_chars] + "…"
        lines.append(f"[{src}] {text}")
    return "\n".join(lines)


def generate_layout(
    city: str,
    keywords: list[str],
    store_width_mm: float,
    store_depth_mm: float,
    market_signals: MarketSignals | None = None,
    context: list[dict] | None = None,
) -> LayoutPlan:
    """Produce a validated :class:`LayoutPlan` via RAG + LLM (or mock)."""
    if context is None:
        context = retrieve_context(city, keywords)

    parser = PydanticOutputParser(pydantic_object=LayoutPlan)
    template = _PROMPT_PATH.read_text(encoding="utf-8")
    signals_json = (
        json.dumps(market_signals.model_dump(), default=str, indent=2)
        if market_signals is not None
        else "(no market signals provided)"
    )
    prompt = template.format(
        city=city,
        store_width_mm=store_width_mm,
        store_depth_mm=store_depth_mm,
        market_signals=signals_json,
        retrieved_context=_format_context(context),
        format_instructions=parser.get_format_instructions(),
    )

    llm = get_llm()
    response = llm.invoke(prompt)
    content = getattr(response, "content", response)
    try:
        plan = parser.parse(content)
    except Exception:
        # Robust fallback so the graph always yields a renderable plan.
        plan = build_mock_layout(store_width_mm, store_depth_mm, keywords, city)
    return plan


def layout_strategist_node(state: CopilotState) -> dict:
    """LangGraph node: retrieve context and generate the layout plan."""
    city = state.get("city", "Surat")
    market = state.get("market_signals")
    keywords = (
        market.top_keywords() if isinstance(market, MarketSignals) else None
    ) or state.get("keywords") or []
    width = float(state.get("store_width_mm", 12000))
    depth = float(state.get("store_depth_mm", 9000))

    errors: list[str] = []
    try:
        context = retrieve_context(city, keywords)
    except Exception as exc:  # pragma: no cover - defensive
        context = []
        errors.append(f"retrieval failed: {exc}")

    plan = generate_layout(
        city, keywords, width, depth, market_signals=market, context=context
    )

    out: dict = {"retrieved_context": context, "layout_plan": plan}
    if errors:
        out["errors"] = errors
    return out
