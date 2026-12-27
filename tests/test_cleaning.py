from app.ingest.cleaning import (
    clean_console_line,
    clean_fastapi_markdown,
    clean_pdf_text,
    clean_prose_line,
    html_to_text,
    normalize_whitespace,
    plain_heading,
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


def test_console_lines_lose_rendering_tags_and_entities() -> None:
    line = (
        '<span style="x"><font color="#D3D7CF"> INFO </font></span> <b>[</b>&apos;/a&apos;<b>]</b>'
    )
    assert clean_console_line(line) == " INFO  ['/a']"


def test_only_console_blocks_are_rewritten() -> None:
    text = "```console\n<b>run</b> &lt;x&gt;\n```\n```html\n<b>run</b> &lt;x&gt;\n```"
    assert clean_fastapi_markdown(text).split("\n") == [
        "```console",
        "run <x>",
        "```",
        "```html",
        "<b>run</b> &lt;x&gt;",
        "```",
    ]


def test_pdf_text_ligatures_become_letters() -> None:
    assert clean_pdf_text("diﬃculty, oﬀensive, speciﬁcation, ﬂow") == (
        "difficulty, offensive, specification, flow"
    )


def test_dfn_and_abbr_titles_in_either_quote_style() -> None:
    line = 'a <dfn title=\'called "teardown"\'>cleanup</dfn> and <abbr title="Mapper">ORM</abbr>'
    assert clean_prose_line(line) == 'a cleanup (called "teardown") and ORM (Mapper)'


def test_plain_heading_strips_emphasis_and_backticks() -> None:
    assert plain_heading("Step 4: define the **path operation** `function`") == (
        "Step 4: define the path operation function"
    )


def test_html_to_text_converts_leftover_markup() -> None:
    assert html_to_text("<code>a &lt; b</code>") == "`a < b`"
    assert html_to_text('<img src="x.png" alt="Flow diagram">') == "Flow diagram"
    assert html_to_text('<img src="x.png" alt="">') == ""
    assert html_to_text('<img class="shadow" src="x.png">') == ""
    assert html_to_text("<details><summary>More</summary>body</details>") == "More:body"
    assert html_to_text('<a href="https://e.com">site</a>') == "[site](https://e.com)"
    assert html_to_text("x&nbsp;y &amp; <small>z</small>") == "x\xa0y & z"
    table = "<table><tr><th>A</th><th>B</th></tr><tr><td>1</td><td>2</td></tr></table>"
    assert html_to_text(table).strip() == "A | B; 1 | 2"


def test_prose_cleaning_leaves_inline_code_alone() -> None:
    assert clean_prose_line("forms (`<form></form>`) and <code>x</code>") == (
        "forms (`<form></form>`) and `x`"
    )
