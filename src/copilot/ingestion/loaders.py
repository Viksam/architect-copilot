"""Document loaders for the ingestion pipeline.

Reads PDF/TXT/MD source files from a resources directory and returns
``(source_document_label, text)`` tuples. The label is a short, stable name
used as retrieval metadata (e.g. ``"Brand_Book"``).
"""
from __future__ import annotations

from pathlib import Path

# Explicit, human-friendly labels keyed by filename. Falls back to the cleaned
# stem for anything not listed here.
_LABEL_MAP: dict[str, str] = {
    "Blue_Retail_Brand_Book_v4.pdf": "Brand_Book",
    "Store_Leasing_Agreement_Surat.pdf": "Leasing_Agreement",
    "National_Building_Code_Accessibility_Chapter.txt": "Building_Code",
    "Fixture_Catalog_Q3_2025.pdf": "Fixture_Catalog",
    "Retail_Design_Best_Practices.md.txt": "Best_Practices",
}

_TEXT_SUFFIXES = {".txt", ".md"}
_SUPPORTED_SUFFIXES = {".pdf", ".txt", ".md"}


def source_label(filename: str) -> str:
    """Derive a clean ``source_document`` label from a filename."""
    if filename in _LABEL_MAP:
        return _LABEL_MAP[filename]
    # Strip all recognized extensions (handles ``.md.txt``) then keep the stem.
    name = filename
    while True:
        stem, dot, ext = name.rpartition(".")
        if dot and f".{ext.lower()}" in _SUPPORTED_SUFFIXES:
            name = stem
            continue
        break
    return name


def _read_pdf(path: Path) -> str:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    pages = [page.extract_text() or "" for page in reader.pages]
    return "\n".join(pages)


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def load_documents(resources_dir: str) -> list[tuple[str, str]]:
    """Load every supported file under ``resources_dir``.

    Returns ``(source_document_label, text)`` per file. Files with unsupported
    extensions (e.g. notebooks) are skipped.
    """
    root = Path(resources_dir)
    docs: list[tuple[str, str]] = []
    for path in sorted(root.iterdir()):
        if not path.is_file():
            continue
        suffix = path.suffix.lower()
        if suffix not in _SUPPORTED_SUFFIXES:
            continue
        if suffix == ".pdf":
            text = _read_pdf(path)
        else:
            text = _read_text(path)
        docs.append((source_label(path.name), text))
    return docs
