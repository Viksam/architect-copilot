"""Tests for the ingestion pipeline and vector store (offline hash mode)."""
from __future__ import annotations

import pytest

from copilot.ingestion.chunk import chunk_text


@pytest.fixture()
def temp_settings(tmp_path, monkeypatch):
    """Point CHROMA_DIR at a temp dir and reset the cached settings.

    Forces the offline hash-embedding backend via ``USE_VERTEX=0`` so the test
    is deterministic regardless of a developer's local ``.env`` (which may set
    ``GCP_PROJECT``/``USE_VERTEX`` to enable live Vertex).
    """
    monkeypatch.setenv("CHROMA_DIR", str(tmp_path / "chroma"))
    monkeypatch.setenv("USE_VERTEX", "0")
    monkeypatch.delenv("GCP_PROJECT", raising=False)

    from copilot import config

    config.get_settings.cache_clear()
    settings = config.get_settings()
    assert settings.use_vertex is False
    yield settings
    config.get_settings.cache_clear()


def test_chunk_text_overlapping_non_empty():
    text = "abcdefghij" * 30  # 300 chars
    chunks = chunk_text(text, chunk_size=100, overlap=20)

    assert len(chunks) > 1
    assert all(c.strip() for c in chunks)
    # Each window starts 80 chars after the previous (chunk_size - overlap),
    # so consecutive chunks share the 20-char overlap region.
    assert chunks[0][-20:] == chunks[1][:20]


def test_chunk_text_skips_empty():
    assert chunk_text("") == []
    assert chunk_text("   \n   ", chunk_size=2, overlap=0) == []


def test_batch_by_limits_respects_instance_and_token_caps():
    from copilot import vectorstore

    # 600 short inputs must split into batches no larger than the instance cap.
    short = ["short text"] * 600
    batches = vectorstore._batch_by_limits(short)
    assert all(len(b) <= vectorstore._MAX_EMBED_BATCH for b in batches)
    assert sum(len(b) for b in batches) == 600
    assert len(batches) >= 3  # 600 / 250 -> at least 3 batches

    # A few very large inputs must split by the token budget even when the
    # instance count is tiny (mirrors the Vertex 20k-token-per-request limit).
    big = ["x" * 40000] * 4  # ~10k estimated tokens each
    big_batches = vectorstore._batch_by_limits(big)
    assert len(big_batches) > 1
    for b in big_batches:
        est = sum(max(1, len(t) // vectorstore._CHARS_PER_TOKEN) for t in b)
        assert est <= vectorstore._MAX_EMBED_TOKENS
    assert sum(len(b) for b in big_batches) == 4


def test_upsert_query_and_where_filter(temp_settings):
    from copilot import vectorstore

    collection = vectorstore.get_collection()
    vectorstore.upsert(
        ids=["A-0", "B-0"],
        documents=[
            "retail store fixtures and shelving for apparel display",
            "national building code accessibility ramp width requirements",
        ],
        metadatas=[
            {"source_document": "Fixture_Catalog", "chunk_index": 0},
            {"source_document": "Building_Code", "chunk_index": 0},
        ],
        collection=collection,
    )

    hits = vectorstore.query("apparel display fixtures", k=2, collection=collection)
    assert hits, "expected at least one hit"
    top = hits[0]
    assert "fixtures" in top["text"]
    assert top["source_document"] == "Fixture_Catalog"
    assert top["score"] > 0.0

    # where-filtering restricts results to the requested source_document.
    filtered = vectorstore.query(
        "accessibility",
        k=5,
        where={"source_document": "Building_Code"},
        collection=collection,
    )
    assert filtered
    assert all(h["source_document"] == "Building_Code" for h in filtered)
