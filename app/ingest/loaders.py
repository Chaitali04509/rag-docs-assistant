"""Loaders for .md, .html, .pdf and .txt files. Each returns a list of Documents."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

from bs4 import BeautifulSoup, NavigableString, Tag
from pypdf import PdfReader

from app.ingest.cleaning import (
    FENCE,
    clean_fastapi_markdown,
    clean_pdf_text,
    normalize_whitespace,
    plain_heading,
    split_heading_anchor,
    strip_repeated_edges,
)
from app.ingest.models import Document, make_content_hash, make_doc_id

HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
MAX_TITLE_CHARS = 120

Loader = Callable[[Path, str, str | None, str | None], list[Document]]


def load_markdown(
    path: Path, source_path: str, base_url: str | None = None, title: str | None = None
) -> list[Document]:
    data = path.read_bytes()
    text = clean_fastapi_markdown(data.decode("utf-8"))
    return _sections_to_documents(text, path, source_path, data, "md", base_url, title)


def load_html(
    path: Path, source_path: str, base_url: str | None = None, title: str | None = None
) -> list[Document]:
    data = path.read_bytes()
    soup = BeautifulSoup(data, "html.parser")
    page_title = title or _html_title(soup)
    text = _html_to_markdown(soup)
    return _sections_to_documents(text, path, source_path, data, "html", base_url, page_title)


def load_pdf(
    path: Path, source_path: str, base_url: str | None = None, title: str | None = None
) -> list[Document]:
    data = path.read_bytes()
    reader = PdfReader(path)
    meta_title = reader.metadata.title if reader.metadata else None
    doc_title = title or clean_pdf_text(meta_title or "").strip() or path.stem
    pages = strip_repeated_edges(
        [clean_pdf_text(page.extract_text() or "") for page in reader.pages]
    )
    outline = _pdf_outline(reader)

    docs = []
    for index, raw in enumerate(pages):
        page_no = index + 1  # pypdf counts from 0; citations use the viewer's 1-based pages
        text = normalize_whitespace(raw)
        if not text:
            continue
        section_path = _section_for_page(outline, page_no)
        docs.append(
            Document(
                doc_id=make_doc_id(source_path),
                source_path=source_path,
                file_type="pdf",
                title=doc_title,
                text=text,
                content_hash=make_content_hash(data),
                page=page_no,
                section=section_path[-1] if section_path else None,
                section_path=section_path,
                url=f"{base_url}#page={page_no}" if base_url else None,
            )
        )
    return docs


def load_text(
    path: Path, source_path: str, base_url: str | None = None, title: str | None = None
) -> list[Document]:
    data = path.read_bytes()
    text = normalize_whitespace(data.decode("utf-8"))
    if not text:
        return []
    first_line = text.split("\n", 1)[0][:MAX_TITLE_CHARS]
    return [
        Document(
            doc_id=make_doc_id(source_path),
            source_path=source_path,
            file_type="txt",
            title=title or first_line or path.stem,
            text=text,
            content_hash=make_content_hash(data),
            url=base_url,
        )
    ]


LOADERS: dict[str, Loader] = {
    ".md": load_markdown,
    ".markdown": load_markdown,
    ".html": load_html,
    ".htm": load_html,
    ".pdf": load_pdf,
    ".txt": load_text,
}


def load_file(
    path: Path, source_path: str, base_url: str | None = None, title: str | None = None
) -> list[Document]:
    loader = LOADERS.get(path.suffix.lower())
    if loader is None:
        raise ValueError(f"Unsupported file type: {path.suffix}")
    return loader(path, source_path, base_url, title)


def _sections_to_documents(
    text: str,
    path: Path,
    source_path: str,
    data: bytes,
    file_type: str,
    base_url: str | None,
    title: str | None,
) -> list[Document]:
    sections = _split_sections(text)
    doc_title = title or _first_h1(text) or path.stem
    docs = []
    for section_path, anchor, body in sections:
        body = normalize_whitespace(body)
        if not body:
            continue
        url = base_url
        if base_url and anchor:
            url = f"{base_url}#{anchor}"
        docs.append(
            Document(
                doc_id=make_doc_id(source_path),
                source_path=source_path,
                file_type=file_type,
                title=doc_title,
                text=body,
                content_hash=make_content_hash(data),
                section=section_path[-1] if section_path else None,
                section_path=section_path,
                url=url,
            )
        )
    return docs


def _split_sections(text: str) -> list[tuple[tuple[str, ...], str | None, str]]:
    """Split Markdown at headings outside code fences.

    Returns (heading path, anchor, body) per section. The body starts with its own
    heading line so the heading text stays searchable.
    """
    sections: list[tuple[tuple[str, ...], str | None, str]] = []
    stack: list[tuple[int, str]] = []
    anchor: str | None = None
    current: list[str] = []
    in_code = False

    def flush() -> None:
        sections.append((tuple(t for _, t in stack), anchor, "\n".join(current)))

    for line in text.split("\n"):
        if FENCE.match(line):
            in_code = not in_code
        match = None if in_code else HEADING.match(line)
        if not match:
            current.append(line)
            continue
        flush()
        level = len(match.group(1))
        heading, anchor = split_heading_anchor(match.group(2))
        while stack and stack[-1][0] >= level:
            stack.pop()
        stack.append((level, plain_heading(heading)))
        # The body keeps the heading's Markdown; section names and titles use plain text.
        current = [f"{match.group(1)} {heading}"]
    flush()
    # A body that is only its heading line carries no content of its own.
    return [s for s in sections if s[2].strip() and not _is_heading_only(s[2])]


def _first_h1(text: str) -> str | None:
    """Plain text of the first '# ' heading outside code, even if its section is empty."""
    in_code = False
    for line in text.split("\n"):
        if FENCE.match(line):
            in_code = not in_code
            continue
        match = None if in_code else HEADING.match(line)
        if match and len(match.group(1)) == 1:
            return plain_heading(split_heading_anchor(match.group(2))[0])
    return None


def _is_heading_only(body: str) -> bool:
    lines = [ln for ln in body.split("\n") if ln.strip()]
    return len(lines) == 1 and bool(HEADING.match(lines[0]))


BOILERPLATE_TAGS = ["script", "style", "noscript", "nav", "header", "footer", "aside", "form"]
BLOCK_TAGS = ["p", "div", "section", "article", "blockquote", "li", "dt", "dd", "tr", "br"]


def _html_title(soup: BeautifulSoup) -> str | None:
    if soup.title and soup.title.string:
        return soup.title.string.strip()
    h1 = soup.find("h1")
    return h1.get_text(" ", strip=True) if h1 else None


def _html_to_markdown(soup: BeautifulSoup) -> str:
    """Reduce HTML to Markdown-like text so it can share the Markdown section splitter."""
    for tag in soup.find_all(BOILERPLATE_TAGS):
        tag.decompose()
    for tag in soup.find_all(attrs={"role": "navigation"}):
        tag.decompose()
    root = soup.find("main") or soup.find("article") or soup.body or soup

    for pre in root.find_all("pre"):
        pre.replace_with(NavigableString(f"\n```\n{pre.get_text()}\n```\n"))
    for table in root.find_all("table"):
        rows = [
            " | ".join(cell.get_text(" ", strip=True) for cell in row.find_all(["th", "td"]))
            for row in table.find_all("tr")
        ]
        table.replace_with(NavigableString("\n" + "\n".join(rows) + "\n"))
    for level in range(1, 7):
        for heading in root.find_all(f"h{level}"):
            anchor = f" {{ #{heading['id']} }}" if heading.get("id") else ""
            text = heading.get_text(" ", strip=True)
            heading.replace_with(NavigableString(f"\n\n{'#' * level} {text}{anchor}\n\n"))
    for li in root.find_all("li"):
        li.insert(0, NavigableString("- "))
    for block in root.find_all(BLOCK_TAGS):
        if isinstance(block, Tag):
            block.append(NavigableString("\n"))
    return root.get_text()


def _pdf_outline(reader: PdfReader) -> list[tuple[int, tuple[str, ...]]]:
    """Flatten PDF bookmarks into (1-based start page, heading path), in outline order."""
    entries: list[tuple[int, tuple[str, ...]]] = []

    def walk(items: list, parents: tuple[str, ...]) -> None:
        last: tuple[str, ...] = parents
        for item in items:
            if isinstance(item, list):
                walk(item, last)
                continue
            title = re.sub(r"\s+", " ", clean_pdf_text(item.title or "")).strip()
            # Some bookmarks are bare numbers ("1.") that name nothing.
            if len(title.rstrip(".")) < 3:
                continue
            try:
                page = reader.get_destination_page_number(item) + 1
            except Exception:  # noqa: BLE001 - a broken bookmark should not stop ingestion
                continue
            last = (*parents, title)
            entries.append((page, last))

    try:
        walk(reader.outline, ())
    except Exception:  # noqa: BLE001 - PDFs without a readable outline get no sections
        return []
    return entries


def _section_for_page(outline: list[tuple[int, tuple[str, ...]]], page: int) -> tuple[str, ...]:
    """Section for a page: the first bookmark starting on it, else the latest one before it.

    When two sections start on one page, the page is filed under the first, since
    its text begins there.
    """
    on_page = [path for start, path in outline if start == page]
    if on_page:
        return on_page[0]
    best: tuple[int, tuple[str, ...]] | None = None
    for start, path in outline:
        if start < page and (best is None or start >= best[0]):
            best = (start, path)
    return best[1] if best else ()
