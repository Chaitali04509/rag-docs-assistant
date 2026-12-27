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
