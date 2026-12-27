"""Data model shared by the loaders and the ingest pipeline."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Document:
    """One citable unit of a source file.

    A Markdown or HTML file yields one Document per heading section, a PDF one per
    page, and a text file a single Document. All units of a file share its doc_id
    and content_hash, so the file can be skipped or replaced as a whole.
    """

    doc_id: str
    source_path: str
    file_type: str
    title: str
    text: str
    content_hash: str
    page: int | None = None  # 1-based, PDFs only
    section: str | None = None  # nearest heading
    section_path: tuple[str, ...] = field(default_factory=tuple)  # headings from the top down
    url: str | None = None


def make_doc_id(source_path: str) -> str:
    return hashlib.sha256(source_path.encode("utf-8")).hexdigest()[:16]


def make_content_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
