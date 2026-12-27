"""Split loaded documents into chunks sized for the embedding model.

Each Document from a loader is one unit (a Markdown section or a PDF page). Long
units are split on paragraph boundaries (lines for PDFs and tables), never inside
a code block unless the block alone exceeds the hard cap. Consecutive short units
of the same file are merged. Every chunk is prefixed with its title and section
path, and the prefix counts toward the token cap.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from dataclasses import dataclass

from app.ingest.cleaning import FENCE
from app.ingest.models import Document

TokenCounter = Callable[[str], int]
SENTENCE_END = re.compile(r"(?<=[.!?:;])\s+")


@dataclass(frozen=True)
class ChunkingConfig:
    max_tokens: int = 400  # packing stops before a chunk grows past this
    cap_tokens: int = 450  # hard limit, prefix included; must stay under the model limit
    min_tokens: int = 150  # short units are merged until they reach about this size
    overlap_tokens: int = 50  # carried over between chunks split from one unit

    def __post_init__(self) -> None:
        if not 0 < self.min_tokens <= self.max_tokens <= self.cap_tokens:
            raise ValueError("Need 0 < min_tokens <= max_tokens <= cap_tokens")
        if not 0 <= self.overlap_tokens < self.max_tokens:
            raise ValueError("Need 0 <= overlap_tokens < max_tokens")


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    doc_id: str
    source_path: str
    file_type: str
    title: str
    section: str | None  # section of the first unit in the chunk
    section_end: str | None  # section of the last unit, when units were merged
    section_path: tuple[str, ...]
    page: int | None  # first page (1-based); citations use this
    page_end: int | None
    url: str | None
    content_hash: str
    cleaning_version: int
    chunk_index: int
    text: str  # prefix + body: what is embedded and shown as context
    body: str
    token_count: int
    split_code: bool = False


@dataclass
class _Block:
    text: str
    is_code: bool = False
    split_code: bool = False


@dataclass
class _Draft:
    """A chunk in progress, built from one unit or several merged ones."""

    units: list[Document]
    blocks: list[_Block]
    whole_unit: bool  # the unit was not split, so it may be merged with neighbours
    split_code: bool = False
    tokens: int = 0
    sep: str = "\n\n"

    @property
    def body(self) -> str:
        return self.sep.join(b.text for b in self.blocks)


def make_prefix(unit: Document) -> str:
    path = list(unit.section_path)
    if path and path[0] == unit.title:
        path = path[1:]  # the H1 usually repeats the title
    lines = [unit.title]
    if path:
        lines.append("Section: " + " > ".join(path))
    return "\n".join(lines) + "\n\n"


def chunk_document(
    units: list[Document],
    count_tokens: TokenCounter,
    config: ChunkingConfig,
    cleaning_version: int,
) -> list[Chunk]:
    """Chunk all units of one file, in order."""
    drafts: list[_Draft] = []
    for unit in units:
        drafts.extend(_split_unit(unit, count_tokens, config))
    drafts = _merge_short(drafts, count_tokens, config)
    return [_to_chunk(d, i, count_tokens, cleaning_version) for i, d in enumerate(drafts)]


def _separator(unit: Document) -> str:
    # PDF text has one line per row, with no blank lines between paragraphs.
    return "\n" if unit.file_type == "pdf" else "\n\n"


def _blocks(unit: Document) -> list[_Block]:
    """Paragraphs and whole code blocks for Markdown; lines for PDFs."""
    if unit.file_type == "pdf":
        return [_Block(line) for line in unit.text.split("\n") if line.strip()]
    blocks: list[_Block] = []
    current: list[str] = []
    in_code = False
    for line in unit.text.split("\n"):
        if FENCE.match(line):
            if not in_code and current:
                blocks.append(_Block("\n".join(current)))
                current = []
            current.append(line)
            if in_code:
                blocks.append(_Block("\n".join(current), is_code=True))
                current = []
            in_code = not in_code
            continue
        if in_code or line.strip():
            current.append(line)
        elif current:
            blocks.append(_Block("\n".join(current)))
            current = []
    if current:
        blocks.append(_Block("\n".join(current), is_code=in_code))
    return blocks


def _fit(block: _Block, budget: int, prefix: str, count: TokenCounter) -> list[_Block]:
    """Break one block into pieces that each fit the budget with the prefix."""
    if count(prefix + block.text) <= budget:
        return [block]
    if block.is_code:
        return _split_code(block, budget, prefix, count)
    return [_Block(t) for t in _split_text(block.text, budget, prefix, count)]


# Coarsest first: table rows / lines, then sentences, then words.
_SPLITTERS: list[tuple[Callable[[str], list[str]], str]] = [
    (lambda t: t.split("\n"), "\n"),
    (SENTENCE_END.split, " "),
    (lambda t: t.split(" "), " "),
]


def _split_text(
    text: str, budget: int, prefix: str, count: TokenCounter, level: int = 0
) -> list[str]:
    if count(prefix + text) <= budget:
        return [text]
    if level >= len(_SPLITTERS):
        return _hard_split(text, budget, prefix, count)
    split, joiner = _SPLITTERS[level]
    parts = [p for p in split(text) if p.strip()]
    if len(parts) <= 1:
        return _split_text(text, budget, prefix, count, level + 1)
    packed: list[str] = []
    current: list[str] = []
    for part in parts:
        if current and count(prefix + joiner.join([*current, part])) > budget:
            packed.append(joiner.join(current))
            current = [part]
        else:
            current.append(part)
    packed.append(joiner.join(current))
    out: list[str] = []
    for piece in packed:
        out.extend(_split_text(piece, budget, prefix, count, level + 1))
    return out


def _hard_split(text: str, budget: int, prefix: str, count: TokenCounter) -> list[str]:
    """Last resort for a run of text with no break points: cut by characters."""
    out, start = [], 0
    while start < len(text):
        end = len(text)
        while end > start + 1 and count(prefix + text[start:end]) > budget:
            end = start + (end - start) * 3 // 4
        out.append(text[start:end])
        start = end
    return out


def _split_code(block: _Block, budget: int, prefix: str, count: TokenCounter) -> list[_Block]:
    """Split an oversized code block on line boundaries; each part keeps its fences."""
    lines = block.text.split("\n")
    opener = lines[0]
    has_closer = len(lines) > 1 and FENCE.match(lines[-1]) is not None
    body = lines[1:-1] if has_closer else lines[1:]
    closer = lines[-1] if has_closer else opener.strip()[:3]
    parts: list[_Block] = []
    current: list[str] = []
    for line in body:
        candidate = [opener, *current, line, closer]
        if current and count(prefix + "\n".join(candidate)) > budget:
            parts.append(_Block("\n".join([opener, *current, closer]), True, True))
            current = [line]
        else:
            current.append(line)
    if current:
        parts.append(_Block("\n".join([opener, *current, closer]), True, True))
    return parts


def _overlap(blocks: list[_Block], budget: int, count: TokenCounter) -> list[_Block]:
    """Trailing prose from the previous chunk, up to the overlap budget. Never code."""
    if budget <= 0:
        return []
    taken: list[_Block] = []
    for block in reversed(blocks):
        if block.is_code:
            break
        if count("\n".join(b.text for b in [block, *taken])) <= budget:
            taken.insert(0, block)
            continue
        if not taken:
            # The last paragraph alone is too long: carry its final sentences instead.
            sentences = SENTENCE_END.split(block.text)
            tail: list[str] = []
            for sentence in reversed(sentences):
                if count(" ".join([sentence, *tail])) > budget:
                    break
                tail.insert(0, sentence)
            if tail:
                taken = [_Block(" ".join(tail))]
        break
    return taken


def _split_unit(unit: Document, count: TokenCounter, config: ChunkingConfig) -> list[_Draft]:
    prefix = make_prefix(unit)
    sep = _separator(unit)
    blocks: list[_Block] = []
    for block in _blocks(unit):
        # Prose is split down to the packing target; code only when it breaks the hard cap.
        budget = config.cap_tokens if block.is_code else config.max_tokens
        blocks.extend(_fit(block, budget, prefix, count))

    pieces: list[tuple[list[_Block], int]] = []  # (blocks, how many lead blocks are overlap)
    current: list[_Block] = []
    n_overlap = 0
    for block in blocks:
        candidate = [*current, block]
        text = prefix + sep.join(b.text for b in candidate)
        if current and len(current) > n_overlap and count(text) > config.max_tokens:
            pieces.append((current, n_overlap))
            carried = _overlap(current[n_overlap:], config.overlap_tokens, count)
            current = [*carried, block]
            n_overlap = len(carried)
            if count(prefix + sep.join(b.text for b in current)) > config.cap_tokens:
                current, n_overlap = [block], 0
        else:
            current = candidate
    if current:
        pieces.append((current, n_overlap))

    # A small tail goes back into the previous piece if the result still fits the cap.
    if len(pieces) > 1:
        tail, tail_overlap = pieces[-1]
        prev, prev_overlap = pieces[-2]
        merged = prev + tail[tail_overlap:]
        if (
            count(prefix + sep.join(b.text for b in tail)) < config.min_tokens
            and count(prefix + sep.join(b.text for b in merged)) <= config.cap_tokens
        ):
            pieces[-2:] = [(merged, prev_overlap)]

    whole = len(pieces) == 1
    return [
        _Draft(
            units=[unit],
            blocks=piece,
            whole_unit=whole,
            split_code=any(b.split_code for b in piece),
            tokens=count(prefix + sep.join(b.text for b in piece)),
            sep=sep,
        )
        for piece, _ in pieces
        if any(b.text.strip() for b in piece)
    ]


def _merge_short(drafts: list[_Draft], count: TokenCounter, config: ChunkingConfig) -> list[_Draft]:
    """Merge short whole units into a neighbour (forward), keeping each chunk under the cap."""

    def merged_tokens(a: _Draft, b: _Draft) -> int:
        return count(make_prefix(a.units[0]) + a.sep.join([a.body, b.body]))

    def merge(a: _Draft, b: _Draft) -> _Draft:
        return _Draft(
            units=a.units + b.units,
            blocks=a.blocks + b.blocks,
            whole_unit=a.whole_unit and b.whole_unit,
            split_code=a.split_code or b.split_code,
            tokens=merged_tokens(a, b),
            sep=a.sep,
        )

    out: list[_Draft] = []
    for draft in drafts:
        prev = out[-1] if out else None
        # The short side must be a whole unit; it may join a piece of a split unit.
        short_prev = prev is not None and prev.whole_unit and prev.tokens < config.min_tokens
        short_next = draft.whole_unit and draft.tokens < config.min_tokens
        if (
            prev is not None
            and (short_prev or short_next)
            and merged_tokens(prev, draft) <= config.cap_tokens
        ):
            out[-1] = merge(prev, draft)
        else:
            out.append(draft)
    return out


def _to_chunk(draft: _Draft, index: int, count: TokenCounter, cleaning_version: int) -> Chunk:
    first, last = draft.units[0], draft.units[-1]
    prefix = make_prefix(first)
    body = draft.body
    text = prefix + body
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]
    return Chunk(
        chunk_id=f"{first.doc_id}-{index:04d}-{digest}",
        doc_id=first.doc_id,
        source_path=first.source_path,
        file_type=first.file_type,
        title=first.title,
        section=first.section,
        section_end=last.section if last is not first else None,
        section_path=first.section_path,
        page=first.page,
        page_end=last.page if first.page is not None else None,
        url=first.url,
        content_hash=first.content_hash,
        cleaning_version=cleaning_version,
        chunk_index=index,
        text=text,
        body=body,
        token_count=count(text),
        split_code=draft.split_code,
    )
