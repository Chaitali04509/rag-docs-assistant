from pathlib import Path

import pytest

from app.ingest.loaders import load_file
from app.ingest.models import make_doc_id


def test_markdown_sections_metadata_and_cleaning(corpus: Path) -> None:
    path = corpus / "docs/guide.md"
    docs = load_file(path, "raw/docs/guide.md", base_url="https://example.com/guide/")

    assert [d.section for d in docs] == ["Sample Guide", "Installing", "Deep Section", "Last"]
    assert all(d.title == "Sample Guide" for d in docs)
    assert all(d.doc_id == make_doc_id("raw/docs/guide.md") for d in docs)
    assert len({d.content_hash for d in docs}) == 1
    assert all(d.page is None and d.file_type == "md" for d in docs)

    intro, install, deep, last = docs
    assert intro.text == "# Sample Guide\n\nIntro paragraph with extra spaces."
    assert intro.url == "https://example.com/guide/#sample-guide"
    assert deep.section_path == ("Sample Guide", "Installing", "Deep Section")
    assert deep.url == "https://example.com/guide/"  # no anchor on this heading
    assert last.url == "https://example.com/guide/#last"

    # Code is kept verbatim, and a '#' line inside it is not a heading.
    assert "# this comment is not a heading\npip install   sample" in install.text
    assert "{* inside code stays *}" in install.text
    assert "pip (Python package installer)" in install.text
    assert "Tip: Pro tip" in install.text
    assert "Python:\n\nTabbed content." in deep.text


def test_markdown_drops_heading_only_sections(corpus: Path) -> None:
    docs = load_file(corpus / "docs/guide.md", "guide.md")
    assert "Empty Heading" not in [d.section for d in docs]


def test_html_strips_boilerplate_and_keeps_structure(corpus: Path) -> None:
    docs = load_file(corpus / "docs/page.html", "page.html", base_url="https://example.com/p")
    text = "\n".join(d.text for d in docs)

    assert docs[0].title == "Sample HTML Page"
    assert [d.section for d in docs] == ["Sample HTML Page", "Configuration"]
    assert docs[1].url == "https://example.com/p#config"
    for boilerplate in ["Home", "Site banner", "Copyright", "tracking", "color: red"]:
        assert boilerplate not in text
    assert "Opening paragraph with a link inside." in text
    assert "- First item\n- Second item" in text
    assert "```\ndef handler():\n    return 42\n```" in text
    assert "Key | Value\ntimeout | 30" in text


def test_pdf_pages_are_one_based_with_sections(corpus: Path) -> None:
    docs = load_file(corpus / "standard.pdf", "standard.pdf", base_url="https://example.com/s.pdf")

    assert [d.page for d in docs] == [1, 2, 3, 4]
    assert [d.section for d in docs] == [None, "1. Introduction", "2. Controls", "2. Controls"]
    assert docs[0].title == "Sample Standard"
    assert docs[3].url == "https://example.com/s.pdf#page=4"
    assert docs[3].text == "Control AC-1 requires access reviews."
    joined = "\n".join(d.text for d in docs)
    assert "Sample Standard v1" not in joined and "Page " not in joined


def test_text_loader(corpus: Path) -> None:
    (doc,) = load_file(corpus / "notes.txt", "notes.txt")
    assert doc.title == "Plain Text Notes"
    assert doc.text == "Plain Text Notes\n\nThese notes have\n\nirregular spacing."


def test_title_override_wins(corpus: Path) -> None:
    docs = load_file(corpus / "standard.pdf", "standard.pdf", title="Manifest Title")
    assert {d.title for d in docs} == {"Manifest Title"}


def test_unsupported_type_raises(tmp_path: Path) -> None:
    path = tmp_path / "data.csv"
    path.write_text("a,b")
    with pytest.raises(ValueError, match="Unsupported"):
        load_file(path, "data.csv")


FIXTURES = Path(__file__).parent / "fixtures"
LEFTOVERS = [
    "<font",
    "<span",
    "<table",
    "<tr",
    "<td",
    "<img",
    "<details",
    "<summary",
    "<code",
    "</code",
    "<dfn",
    "<abbr",
    "&lt;",
    "&gt;",
    "&nbsp;",
    "&apos;",
    "&amp;",
]


def test_markup_fixture_is_fully_cleaned() -> None:
    docs = load_file(FIXTURES / "markup.md", "markup.md")
    by_section = {d.section: d.text for d in docs}

    # Fix 4: section names and the title are plain text; the body heading keeps its Markdown.
    assert docs[0].title == "Markup Cases"
    assert "Step 1: use the fastapi command" in by_section
    assert by_section["Step 1: use the fastapi command"].startswith(
        "## Step 1: use the `fastapi` *command*"
    )

    # Fix 1: console output is plain text; the html block is byte-identical to the source.
    step = by_section["Step 1: use the fastapi command"]
    assert "$ fastapi run main.py\n INFO   Watching ['/code'] <ok>" in step
    assert '```html\n<span class="kept">&apos;raw&apos;</span>\n```' in step

    # Fix 3: dfn with single quotes, and abbr wrapping <code>.
    assert by_section["Definitions"] == (
        '## Definitions\n\nA cleanup step (also called "teardown code") runs last, '
        "see `ORM` (Object Relational Mapper)."
    )

    # Fix 5: tables, images, details/summary, code, links and entities.
    html = by_section["HTML leftovers"]
    assert "| `contact` | Fields: `contact` fields: Parameter | Type; `name` | `str` |" in html
    assert "Request flow diagram" in html
    assert "screenshot" not in html and "empty.png" not in html
    assert "Dockerfile Preview:\n\nPreview body text." in html
    assert "Use [the example site](https://example.com) & small print\xa0here." in html
    assert "HTML forms (`<form></form>`) keep their inline code." in html

    prose = "\n".join(t for t in by_section.values()).replace(
        '```html\n<span class="kept">&apos;raw&apos;</span>\n```', ""
    )
    assert [p for p in LEFTOVERS if p in prose] == []


def test_pdf_ligatures_are_normalized_without_changing_pages(tmp_path: Path) -> None:
    from tests.conftest import make_pdf

    pages = [["Header", "the \\256rst speci\\256cation"], ["Header", "\\257ow"], ["Header", "end"]]
    path = make_pdf(tmp_path / "lig.pdf", pages=pages, outline=[("Speci\ufb01cation", 1)])
    docs = load_file(path, "lig.pdf")

    assert [d.page for d in docs] == [1, 2, 3]
    assert docs[0].text == "the first specification"
    assert docs[1].text == "flow"
    assert docs[0].section == "Specification"
    assert not any(ch in d.text for d in docs for ch in "\ufb00\ufb01\ufb02\ufb03\ufb04")
