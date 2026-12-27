import pytest

from app.ingest.chunking import ChunkingConfig, chunk_document, make_prefix
from app.ingest.models import Document

CFG = ChunkingConfig(max_tokens=60, cap_tokens=70, min_tokens=25, overlap_tokens=10)


def count(text: str) -> int:
    return len(text.split()) + 2


def unit(text: str, section: str = "Sec", page: int | None = None, file_type: str = "md",
         title: str = "Doc") -> Document:  # fmt: skip
    return Document(
        doc_id="doc1", source_path="raw/doc.md", file_type=file_type, title=title, text=text,
        content_hash="h" * 64, page=page, section=section, section_path=(title, section),
        url=f"https://example.com/doc#{section.lower()}",
    )  # fmt: skip


def words(n: int, tag: str) -> str:
    return " ".join(f"{tag}{i}" for i in range(n)) + "."


def chunk(units, cfg=CFG):
    return chunk_document(units, count, cfg, cleaning_version=7)


def test_config_rejects_inconsistent_sizes() -> None:
    with pytest.raises(ValueError):
        ChunkingConfig(max_tokens=500, cap_tokens=450)
    with pytest.raises(ValueError):
        ChunkingConfig(min_tokens=10, max_tokens=50, cap_tokens=60, overlap_tokens=50)


def test_small_unit_is_one_chunk_with_prefix_and_metadata() -> None:
    (c,) = chunk([unit("## Sec\n\n" + words(30, "a"))])
    assert c.text == "Doc\nSection: Sec\n\n## Sec\n\n" + words(30, "a")
    assert c.text == make_prefix(unit("x")) + c.body
    assert (c.doc_id, c.source_path, c.title, c.section, c.section_end) == (
        "doc1", "raw/doc.md", "Doc", "Sec", None,
    )  # fmt: skip
    assert c.url == "https://example.com/doc#sec"
    assert c.content_hash == "h" * 64 and c.cleaning_version == 7
    assert c.token_count == count(c.text)


def test_long_unit_splits_on_paragraphs_with_overlap() -> None:
    # Paragraphs of four short sentences, like real prose.
    paragraphs = [" ".join(words(4, f"p{i}s{j}x") for j in range(4)) for i in range(6)]
    chunks = chunk([unit("\n\n".join(paragraphs))])

    assert len(chunks) > 1
    assert all(c.token_count <= CFG.cap_tokens for c in chunks)
    for p in paragraphs:  # each paragraph appears whole in some chunk
        assert any(p in c.body for c in chunks)
    # The next chunk opens with the last sentences of the previous one (overlap).
    carried = chunks[1].body.split("\n\n")[0]
    assert chunks[0].body.endswith(carried)
    assert 0 < count(carried) - 2 <= CFG.overlap_tokens


def test_code_block_under_cap_is_never_split() -> None:
    code = "```python\n" + "\n".join(f"x{i} = {i}" for i in range(18)) + "\n```"
    text = "\n\n".join([words(25, "intro"), code, words(25, "outro")])
    chunks = chunk([unit(text)])

    assert sum(code in c.body for c in chunks) == 1
    assert not any(c.split_code for c in chunks)
    assert all(c.token_count <= CFG.cap_tokens for c in chunks)


def test_oversized_code_block_splits_on_lines_with_fences() -> None:
    lines = [f"value_{i} = compute({i})" for i in range(80)]
    code = "```python\n" + "\n".join(lines) + "\n```"
    chunks = chunk([unit(code)])

    assert len(chunks) > 1 and all(c.split_code for c in chunks)
    assert all(c.token_count <= CFG.cap_tokens for c in chunks)
    for c in chunks:
        assert c.body.startswith("```python\n") and c.body.endswith("\n```")
    kept = [ln for c in chunks for ln in c.body.split("\n")[1:-1]]
    assert kept == lines  # every line once, in order, none cut


def test_pdf_page_splits_on_lines_and_keeps_page() -> None:
    rows = [f"PO.{i}.1 | Task {i} | " + words(6, f"r{i}x") for i in range(20)]
    chunks = chunk([unit("\n".join(rows), section="PO", page=14, file_type="pdf")])

    assert len(chunks) > 1
    assert all(c.page == 14 and c.page_end == 14 for c in chunks)
    assert all(c.token_count <= CFG.cap_tokens for c in chunks)
    for row in rows:
        assert any(row in c.body.split("\n") for c in chunks)


def test_consecutive_short_units_merge_with_section_and_page_range() -> None:
    units = [unit(words(8, x), section=x.upper(), page=i + 1, file_type="pdf")
             for i, x in enumerate("abcd")]  # fmt: skip
    (merged,) = chunk(units)

    assert (merged.section, merged.section_end) == ("A", "D")
    assert (merged.page, merged.page_end) == (1, 4)
    assert merged.token_count >= CFG.min_tokens
    assert merged.url == units[0].url  # citations point at the first unit


def test_merging_stops_when_the_next_unit_would_break_the_cap() -> None:
    units = [
        unit(words(5, "a"), section="A", page=1, file_type="pdf"),
        unit(words(5, "b"), section="B", page=2, file_type="pdf"),
        unit(words(60, "d"), section="D", page=3, file_type="pdf"),
    ]
    first, second = chunk(units)

    assert (first.page, first.page_end, first.section_end) == (1, 2, "B")
    assert first.token_count < CFG.min_tokens  # D did not fit, so it stays short
    assert (second.page, second.section) == (3, "D")
    assert all(c.token_count <= CFG.cap_tokens for c in (first, second))


def test_short_unit_joins_split_neighbour_when_it_fits() -> None:
    long_unit = unit("\n\n".join(words(20, f"p{i}x") for i in range(5)), section="Long")
    recap = unit("## Recap\n\nShort recap.", section="Recap")
    chunks = chunk([long_unit, recap])

    assert chunks[-1].section_end == "Recap"
    assert "Short recap." in chunks[-1].body


def test_unbreakable_text_is_cut_under_cap() -> None:
    def char_count(text: str) -> int:
        return len(text) // 20 + 2

    chunks = chunk_document([unit("x" * 3000)], char_count, CFG, 1)
    assert len(chunks) > 1
    assert all(char_count(c.text) <= CFG.cap_tokens for c in chunks)
    assert "".join(c.body for c in chunks) == "x" * 3000


def test_no_empty_chunks_and_ids_are_stable_and_unique() -> None:
    units = [unit("\n\n".join(words(20, f"u{j}p{i}x") for i in range(4)), section=f"S{j}")
             for j in range(3)]  # fmt: skip
    first, second = chunk(units), chunk(units)

    assert [c.chunk_id for c in first] == [c.chunk_id for c in second]
    assert len({c.chunk_id for c in first}) == len(first)
    assert all(c.body.strip() for c in first)
    assert [c.chunk_index for c in first] == list(range(len(first)))

    changed = chunk([unit("different text " + words(10, "z"), section="S0"), *units[1:]])
    assert changed[0].chunk_id != first[0].chunk_id
