"""Character-window text chunking for ingestion."""
from __future__ import annotations


def chunk_text(
    text: str, chunk_size: int = 1000, overlap: int = 150
) -> list[str]:
    """Split ``text`` into overlapping character windows.

    Consecutive windows advance by ``chunk_size - overlap`` characters so each
    chunk shares ``overlap`` characters with its predecessor. Empty/whitespace
    chunks are skipped.
    """
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    if not 0 <= overlap < chunk_size:
        raise ValueError("overlap must satisfy 0 <= overlap < chunk_size")

    step = chunk_size - overlap
    chunks: list[str] = []
    start = 0
    length = len(text)
    while start < length:
        window = text[start : start + chunk_size]
        if window.strip():
            chunks.append(window)
        start += step
    return chunks
