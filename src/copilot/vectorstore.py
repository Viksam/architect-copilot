"""Thin wrapper over a persistent ChromaDB collection.

Centralizes client/collection creation and document upsert/query so the rest of
the system never touches the chromadb API directly. The configured embedding
provider (Vertex or the offline hash fallback) is bridged into chromadb via an
``EmbeddingFunction`` adapter.
"""
from __future__ import annotations

from typing import Any

import chromadb

from copilot.config import get_settings
from copilot.embeddings import get_embeddings


# Newer chromadb exposes an ``EmbeddingFunction`` base that supplies sensible
# defaults (``embed_query`` -> ``__call__``, ``is_legacy``, retries). We subclass
# it when available and fall back to a plain object for older versions that only
# require ``__call__`` (+ ``name``).
try:  # pragma: no cover - import shape varies by chromadb version
    from chromadb import EmbeddingFunction as _ChromaEmbeddingFunction

    _EF_BASE: Any = _ChromaEmbeddingFunction
except Exception:  # pragma: no cover
    _EF_BASE = object


# Vertex AI's embedding endpoint enforces two per-request limits:
#   * at most 250 instances ("250 instance(s) is allowed per prediction"), and
#   * at most 20000 input tokens across the batch.
# We greedily pack inputs into batches that respect both. Tokens are estimated
# conservatively from character length (~4 chars/token) so we stay safely under
# the token cap regardless of content density. The offline mock embeddings have
# no such limits but batching is harmless there.
_MAX_EMBED_BATCH = 250
_MAX_EMBED_TOKENS = 18000
_CHARS_PER_TOKEN = 4


def _batch_by_limits(texts: list[str]) -> list[list[str]]:
    """Split ``texts`` into batches under the instance and token caps."""
    batches: list[list[str]] = []
    current: list[str] = []
    current_tokens = 0
    for text in texts:
        est_tokens = max(1, len(text) // _CHARS_PER_TOKEN)
        if current and (
            len(current) >= _MAX_EMBED_BATCH
            or current_tokens + est_tokens > _MAX_EMBED_TOKENS
        ):
            batches.append(current)
            current = []
            current_tokens = 0
        current.append(text)
        current_tokens += est_tokens
    if current:
        batches.append(current)
    return batches


class _EmbeddingFunctionAdapter(_EF_BASE):
    """Adapt our embeddings object to the chromadb ``EmbeddingFunction`` API.

    Implements ``__call__`` (documents) and ``embed_query`` (queries) plus a
    ``name`` method, satisfying both older and newer chromadb interfaces
    defensively. When the chromadb base class is available we inherit its
    defaults; otherwise these methods stand alone.
    """

    def __init__(self) -> None:
        self._embeddings = get_embeddings()

    def __call__(self, input: list[str]) -> list[list[float]]:  # noqa: A002
        embeddings: list[list[float]] = []
        for batch in _batch_by_limits(list(input)):
            embeddings.extend(self._embeddings.embed_documents(batch))
        return embeddings

    def embed_query(self, input: list[str]) -> list[list[float]]:  # noqa: A002
        """Embed query text(s). Chroma passes a list even for a single query."""
        return self._embeddings.embed_documents(list(input))

    @staticmethod
    def name() -> str:
        """Stable identifier required by newer chromadb versions.

        Declared as a ``staticmethod`` so chromadb's registration path can call
        it both as ``instance.name()`` and ``Class.name()``.
        """
        return "copilot-embeddings"

    def get_config(self) -> dict:
        """Config payload chroma persists alongside the collection."""
        return {}

    @classmethod
    def build_from_config(cls, config: dict) -> "_EmbeddingFunctionAdapter":
        """Reconstruct the adapter from persisted config (no state to restore)."""
        return cls()


def get_client(path: str | None = None) -> "chromadb.api.ClientAPI":
    """Return a persistent chromadb client.

    ``path`` overrides ``settings.chroma_dir`` (handy for tests using a temp
    directory).
    """
    settings = get_settings()
    return chromadb.PersistentClient(path=path or settings.chroma_dir)


def _embedding_function() -> Any:
    return _EmbeddingFunctionAdapter()


def get_collection(client: "chromadb.api.ClientAPI | None" = None):
    """Create or fetch the configured collection with our embedding function."""
    settings = get_settings()
    client = client or get_client()
    return client.get_or_create_collection(
        name=settings.chroma_collection,
        embedding_function=_embedding_function(),
    )


def upsert(
    ids: list[str],
    documents: list[str],
    metadatas: list[dict],
    collection=None,
) -> None:
    """Upsert documents (stable ids make this idempotent)."""
    collection = collection or get_collection()
    collection.upsert(ids=ids, documents=documents, metadatas=metadatas)


def query(
    text: str,
    k: int = 5,
    where: dict | None = None,
    collection=None,
) -> list[dict]:
    """Query the collection, returning hits as similarity-scored dicts.

    Each hit is ``{"text", "source_document", "score"}`` where ``score`` is a
    cosine-like similarity derived from chromadb's distance.
    """
    collection = collection or get_collection()
    kwargs: dict[str, Any] = {"query_texts": [text], "n_results": k}
    if where:
        kwargs["where"] = where
    res = collection.query(**kwargs)

    documents = (res.get("documents") or [[]])[0]
    metadatas = (res.get("metadatas") or [[]])[0]
    distances = (res.get("distances") or [[]])[0]

    hits: list[dict] = []
    for doc, meta, dist in zip(documents, metadatas, distances):
        meta = meta or {}
        hits.append(
            {
                "text": doc,
                "source_document": meta.get("source_document"),
                "score": _distance_to_similarity(dist),
            }
        )
    return hits


def _distance_to_similarity(distance: float | None) -> float:
    """Convert a chromadb distance into a bounded similarity score.

    Chroma's default space is L2 (squared) but cosine collections return a
    distance in ``[0, 2]``. We map monotonically to ``(0, 1]`` so larger means
    more similar regardless of the underlying metric.
    """
    if distance is None:
        return 0.0
    return 1.0 / (1.0 + float(distance))
