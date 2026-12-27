"""Text cleaning: whitespace, FastAPI Markdown markup, and repeated PDF headers/footers."""

from __future__ import annotations

import html
import re
import unicodedata
from collections import Counter

# Bump whenever cleaning output changes, so incremental ingestion reprocesses every file.
CLEANING_VERSION = 2

FENCE = re.compile(r"^\s*(```|~~~)")
FENCE_OPEN_CONSOLE = re.compile(r"^\s*(```|~~~)\s*console\b")
# {* ../../docs_src/app.py hl[3] *} pulls in a code file that is not part of the corpus.
INCLUDE_MARKER = re.compile(r"^\s*\{\*.*\*\}\s*$")
HEADING_ANCHOR = re.compile(r"\s*\{\s*#([\w-]+)\s*\}\s*$")
# FastAPI admonitions and tabs: "/// note | Title" or "//// tab | Python" opens a block,
# and a bare run of slashes closes it.
ADMONITION_OPEN = re.compile(r"^\s*/{3,}\s*(\w+)\s*(?:\|\s*(.*))?$")
ADMONITION_CLOSE = re.compile(r"^\s*/{3,}\s*$")
# Titles may be in double or single quotes: <dfn title='a "quoted" word'>term</dfn>.
ABBR = re.compile(r"""<(abbr|dfn)\s+title=(["'])(.*?)\2\s*>(.*?)</\1>""", re.DOTALL)
HTML_WRAPPER_LINE = re.compile(r"^\s*</?(div|span)\b[^>]*>\s*$")
MULTI_SPACE = re.compile(r"[ \t]+")
INLINE_CODE = re.compile(r"(`+)(.+?)\1")
# Terminal-rendering markup in FastAPI's console examples (colors, underline, bold).
CONSOLE_TAG = re.compile(r"</?(font|span|u|b|i|strong|em)\b[^>]*>", re.IGNORECASE)
HTML_TABLE = re.compile(r"<table\b.*?</table>", re.DOTALL | re.IGNORECASE)
HTML_ROW = re.compile(r"<tr\b[^>]*>(.*?)</tr>", re.DOTALL | re.IGNORECASE)
HTML_CELL = re.compile(r"<t[hd]\b[^>]*>(.*?)</t[hd]>", re.DOTALL | re.IGNORECASE)
HTML_CODE = re.compile(r"<code\b[^>]*>(.*?)</code>", re.DOTALL | re.IGNORECASE)
HTML_LINK = re.compile(
    r"""<a\b[^>]*\bhref=(["'])(.*?)\1[^>]*>(.*?)</a>""", re.DOTALL | re.IGNORECASE
)
HTML_IMG = re.compile(r"<img\b[^>]*>", re.IGNORECASE)
IMG_ALT = re.compile(r"""\balt=(["'])(.*?)\1""", re.IGNORECASE | re.DOTALL)
HTML_SUMMARY = re.compile(r"<summary\b[^>]*>(.*?)</summary>", re.DOTALL | re.IGNORECASE)
# Tags whose text is kept and whose markup is dropped.
HTML_INLINE_TAG = re.compile(
    r"</?(details|small|strong|em|b|i|u|span|font|thead|tbody|br|p|div)\b[^>]*/?>", re.IGNORECASE
)
MD_EMPHASIS = re.compile(r"[*`]")
LIGATURES = re.compile("[\ufb00-\ufb06]")


def split_heading_anchor(heading: str) -> tuple[str, str | None]:
    """Split a trailing '{ #anchor }' off a heading.

    'Optional parameters { #optional-parameters }' -> ('Optional parameters', 'optional-parameters')
    """
    match = HEADING_ANCHOR.search(heading)
    if not match:
        return heading.strip(), None
    return heading[: match.start()].strip(), match.group(1)


def plain_heading(heading: str) -> str:
    """Heading text for titles and section names: '**Step** `one`' -> 'Step one'."""
    return MULTI_SPACE.sub(" ", MD_EMPHASIS.sub("", heading)).strip()


def clean_console_line(line: str) -> str:
    """Drop terminal-rendering tags and decode entities such as &apos; in console output."""
    return html.unescape(CONSOLE_TAG.sub("", line))


def html_to_text(segment: str) -> str:
    """Turn inline HTML left in Markdown prose into plain text or Markdown."""
    segment = HTML_TABLE.sub(_table_to_text, segment)
    segment = HTML_SUMMARY.sub(lambda m: f"{m.group(1).strip()}:", segment)
    segment = HTML_CODE.sub(lambda m: f"`{html.unescape(m.group(1))}`", segment)
    segment = HTML_LINK.sub(lambda m: f"[{m.group(3)}]({m.group(2)})", segment)
    segment = HTML_IMG.sub(_img_alt, segment)
    segment = HTML_INLINE_TAG.sub("", segment)
    return html.unescape(segment)


def _table_to_text(match: re.Match[str]) -> str:
    # Rows become "a | b | c", joined with "; " so a table inside a Markdown table cell
    # stays on one line.
    rows = []
    for row in HTML_ROW.findall(match.group(0)):
        cells = [MULTI_SPACE.sub(" ", c).strip() for c in HTML_CELL.findall(row)]
        rows.append(" | ".join(cells))
    return " " + "; ".join(rows) + " "


def _img_alt(match: re.Match[str]) -> str:
    alt = IMG_ALT.search(match.group(0))
    return alt.group(2).strip() if alt and alt.group(2).strip() else ""


def clean_prose_line(line: str) -> str:
    """Expand <abbr>/<dfn> and convert inline HTML, leaving `inline code` untouched."""
    line = ABBR.sub(lambda m: f"{m.group(4)} ({m.group(3)})", line)
    parts = []
    last = 0
    for code in INLINE_CODE.finditer(line):
        parts.append(html_to_text(line[last : code.start()]))
        parts.append(code.group(0))
        last = code.end()
    parts.append(html_to_text(line[last:]))
    return "".join(parts)


def clean_pdf_text(text: str) -> str:
    """NFKC turns ligature glyphs (U+FB00-FB06, e.g. 'ﬁ') into plain letters ('fi')."""
    return unicodedata.normalize("NFKC", text)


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
    in_console = False
    for line in text.split("\n"):
        if FENCE.match(line):
            in_console = not in_code and bool(FENCE_OPEN_CONSOLE.match(line))
            in_code = not in_code
            out.append(line)
            continue
        if in_code:
            # Only console blocks are rewritten; all other code stays byte-identical.
            out.append(clean_console_line(line) if in_console else line)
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
        out.append(clean_prose_line(line))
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
