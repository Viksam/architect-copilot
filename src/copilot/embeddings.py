"""Embedding providers for the Adaptive Retail Layout Co-pilot.

Two backends share one interface (``embed_documents`` / ``embed_query``):

* Real Vertex AI embeddings when ``settings.use_vertex`` is True.
* A deterministic, offline ``HashEmbeddings`` otherwise — no network calls and
  no model downloads, so retrieval tests run anywhere.
"""
from __future__ import annotations

import math
import re

from copilot.config import get_settings

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokenize(text: str) -> list[str]:
    """Lowercase and split text into alphanumeric tokens."""
    return _TOKEN_RE.findall(text.lower())


class HashEmbeddings:
    """Deterministic local embeddings via feature hashing.

    Each token is bucketed into ``dim`` slots using a stable hash and the
    resulting count vector is L2-normalized. Identical text yields identical
    vectors, and texts sharing tokens share buckets, so cosine similarity is
    meaningful for retrieval.
    """

    def __init__(self, dim: int = 768) -> None:
        self.dim = dim

    def _embed_one(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        for token in _tokenize(text):
            # Stable across processes (Python's built-in hash is salted).
            bucket = self._stable_hash(token) % self.dim
            vec[bucket] += 1.0
        norm = math.sqrt(sum(v * v for v in vec))
        if norm > 0.0:
            vec = [v / norm for v in vec]
        return vec

    @staticmethod
    def _stable_hash(token: str) -> int:
        """A deterministic, process-independent hash for a token."""
        h = 2166136261
        for ch in token.encode("utf-8"):
            h ^= ch
            h = (h * 16777619) & 0xFFFFFFFF
        return h

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of documents."""
        return [self._embed_one(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        """Embed a single query string."""
        return self._embed_one(text)


def get_embeddings():
    """Return an embeddings object for the configured provider.

    The returned object exposes ``embed_documents(list[str]) -> list[list[float]]``
    and ``embed_query(str) -> list[float]``.
    """
    settings = get_settings()
    if settings.use_vertex:
        from langchain_google_vertexai import VertexAIEmbeddings

        return VertexAIEmbeddings(
            model_name=settings.embedding_model,
            project=settings.gcp_project,
            location=settings.gcp_location,
        )
    return HashEmbeddings(dim=settings.embedding_dim)
