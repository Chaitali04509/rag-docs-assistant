"""Text cleaning: whitespace, FastAPI Markdown markup, and repeated PDF headers/footers."""

from __future__ import annotations

import re
from collections import Counter

FENCE = re.compile(r"^\s*(```|~~~)")
# {* ../../docs_src/app.py hl[3] *} pulls in a code file that is not part of the corpus.
INCLUDE_MARKER = re.compile(r"^\s*\{\*.*\*\}\s*$")
HEADING_ANCHOR = re.compile(r"\s*\{\s*#([\w-]+)\s*\}\s*$")
# FastAPI admonitions and tabs: "/// note | Title" or "//// tab | Python" opens a block,
# and a bare run of slashes closes it.
ADMONITION_OPEN = re.compile(r"^\s*/{3,}\s*(\w+)\s*(?:\|\s*(.*))?$")
ADMONITION_CLOSE = re.compile(r"^\s*/{3,}\s*$")
ABBR = re.compile(r'<(abbr|dfn)\s+title="([^"]*)"\s*>(.*?)</\1>', re.DOTALL)
HTML_WRAPPER_LINE = re.compile(r"^\s*</?(div|span)\b[^>]*>\s*$")
MULTI_SPACE = re.compile(r"[ \t]+")


def split_heading_anchor(heading: str) -> tuple[str, str | None]:
    """Split a trailing '{ #anchor }' off a heading.

    'Optional parameters { #optional-parameters }' -> ('Optional parameters', 'optional-parameters')
    """
    match = HEADING_ANCHOR.search(heading)
    if not match:
        return heading.strip(), None
    return heading[: match.start()].strip(), match.group(1)


def normalize_whitespace(text: str) -> str:
    """Collapse runs of spaces and blank lines outside fenced code; leave code untouched."""
    out: list[str] = []
    in_code = False
    blank_run = 0
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if FENCE.match(line):
            in_code = not in_code
            out.append(line.rstrip())
            blank_run = 0
            continue
        if in_code:
            out.append(line.rstrip())
            continue
        line = MULTI_SPACE.sub(" ", line).strip()
        if not line:
            blank_run += 1
            if blank_run > 1:
                continue
        else:
            blank_run = 0
        out.append(line)
    return "\n".join(out).strip()


def clean_fastapi_markdown(text: str) -> str:
    """Remove FastAPI doc-site markup that means nothing outside the site."""
    out: list[str] = []
    in_code = False
    for line in text.split("\n"):
        if FENCE.match(line):
            in_code = not in_code
            out.append(line)
            continue
        if in_code:
            out.append(line)
            continue
        if INCLUDE_MARKER.match(line) or HTML_WRAPPER_LINE.match(line):
            continue
        if ADMONITION_CLOSE.match(line):
            continue
        opened = ADMONITION_OPEN.match(line)
        if opened:
            kind, title = opened.group(1).capitalize(), (opened.group(2) or "").strip()
            if kind == "Tab":
                out.append(f"{title}:")  # e.g. "Python non-Annotated:"
            else:
                out.append(f"{kind}: {title}" if title else f"{kind}:")
            continue
        out.append(ABBR.sub(lambda m: f"{m.group(3)} ({m.group(2)})", line))
    return "\n".join(out)


def _edge_key(line: str) -> str:
    # Page numbers change on every page, so compare lines with digits masked.
    return re.sub(r"\d+", "#", MULTI_SPACE.sub(" ", line).strip().lower())


def strip_repeated_edges(
    pages: list[str], edge_lines: int = 3, min_share: float = 0.5
) -> list[str]:
    """Remove header/footer lines that recur at the top or bottom of many pages."""
    if len(pages) < 3:
        return pages
    split_pages = [[ln for ln in p.split("\n") if ln.strip()] for p in pages]
    counts: Counter[str] = Counter()
    for lines in split_pages:
        edges = {_edge_key(ln) for ln in lines[:edge_lines] + lines[-edge_lines:]}
        counts.update(edges)
    threshold = max(3, int(len(pages) * min_share))
    repeated = {key for key, n in counts.items() if n >= threshold}

    cleaned: list[str] = []
    for lines in split_pages:
        keep = []
        for i, ln in enumerate(lines):
            at_edge = i < edge_lines or i >= len(lines) - edge_lines
            if at_edge and _edge_key(ln) in repeated:
                continue
            keep.append(ln)
        cleaned.append("\n".join(keep))
    return cleaned
