from app.ingest.cleaning import (
    clean_fastapi_markdown,
    normalize_whitespace,
    split_heading_anchor,
    strip_repeated_edges,
)


def test_normalize_whitespace_collapses_prose_but_not_code() -> None:
    text = "a   b\n\n\n\nc\n```\nx  =   1\n\n\n\ny\n```"
    assert normalize_whitespace(text) == "a b\n\nc\n```\nx  =   1\n\n\n\ny\n```"


def test_clean_markdown_strips_site_markup_outside_code() -> None:
    text = "\n".join(
        [
            "{* ../../docs_src/app.py hl[3] *}",
            "/// note | Heads up",
            'Use <abbr title="JSON Web Tokens">JWT</abbr>.',
            "///",
            "//// tab | Python",
            "////",
            "```",
            "{* kept in code *}",
            "///",
            "```",
        ]
    )
    cleaned = clean_fastapi_markdown(text).split("\n")
    assert cleaned == [
        "Note: Heads up",
        "Use JWT (JSON Web Tokens).",
        "Python:",
        "```",
        "{* kept in code *}",
        "///",
        "```",
    ]


def test_split_heading_anchor() -> None:
    assert split_heading_anchor("Optional params { #optional-params }") == (
        "Optional params",
        "optional-params",
    )
    assert split_heading_anchor("Plain heading") == ("Plain heading", None)


def test_strip_repeated_edges_removes_headers_and_page_numbers() -> None:
    words = ["alpha", "bravo", "charlie", "delta", "echo"]
    pages = [
        f"Doc Header\nSection on {w}\nThe {w} body.\nMore about {w}.\nEnd of {w}.\nPage {i}"
        for i, w in enumerate(words, start=1)
    ]
    cleaned = strip_repeated_edges(pages)
    assert cleaned[0] == "Section on alpha\nThe alpha body.\nMore about alpha.\nEnd of alpha."
    assert all("Doc Header" not in p and "Page" not in p for p in cleaned)


def test_strip_repeated_edges_leaves_short_documents_alone() -> None:
    pages = ["Header\nA", "Header\nB"]
    assert strip_repeated_edges(pages) == pages
