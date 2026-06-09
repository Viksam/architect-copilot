"""Ingestion CLI: load -> chunk -> embed -> upsert into ChromaDB.

Run with::

    python -m copilot.ingestion.ingest --resources ./Resources

Stable ids (``f"{label}-{i}"``) make re-runs idempotent: existing chunks are
updated rather than duplicated.
"""
from __future__ import annotations

import argparse

from copilot.ingestion.chunk import chunk_text
from copilot.ingestion.loaders import load_documents
from copilot.vectorstore import get_collection, upsert


def ingest(resources_dir: str = "./Resources") -> dict:
    """Run the ingestion pipeline and return a summary dict."""
    collection = get_collection()
    documents = load_documents(resources_dir)

    total_chunks = 0
    for label, text in documents:
        chunks = chunk_text(text)
        if not chunks:
            continue
        ids = [f"{label}-{i}" for i in range(len(chunks))]
        metadatas = [
            {"source_document": label, "chunk_index": i}
            for i in range(len(chunks))
        ]
        upsert(ids=ids, documents=chunks, metadatas=metadatas, collection=collection)
        total_chunks += len(chunks)

    return {
        "documents": len(documents),
        "chunks": total_chunks,
        "collection_count": collection.count(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest resources into ChromaDB.")
    parser.add_argument(
        "--resources",
        default="./Resources",
        help="Directory containing source documents (default: ./Resources)",
    )
    args = parser.parse_args()

    summary = ingest(args.resources)
    print(
        f"Ingested {summary['documents']} documents into "
        f"{summary['chunks']} chunks. "
        f"Collection now holds {summary['collection_count']} items."
    )


if __name__ == "__main__":
    main()
