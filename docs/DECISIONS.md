# Decisions

## D-001: Document corpus (2026-12-26)

**Decision:** Use the FastAPI documentation (Markdown) plus public NIST standards (PDF) as the corpus for the RAG assistant.

**Why:** The sources are public and legally reusable, the content is technical enough to ask real questions about, and mixing Markdown with PDFs exercises two different loaders. The framing is an onboarding assistant for a software team.

### Sources

| Source | URL | Licence | Version retrieved | Retrieved on | Files used |
| --- | --- | --- | --- | --- | --- |
| FastAPI docs (English) | https://github.com/fastapi/fastapi (docs/en/docs: tutorial, deployment) | MIT | commit a2041abbd9a840b67d3e0567852ac548303bbdde | 2026-12-26 | 60 Markdown files |
| NIST AI RMF 1.0 (AI 100-1) | https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.100-1.pdf | Cover states available free of charge; not redistributed in this repo | January 2023 | 2026-12-26 | 1 PDF (48 pages) |
| NIST AI RMF Generative AI Profile (AI 600-1) | https://doi.org/10.6028/NIST.AI.600-1 | Cover states available free of charge; not redistributed in this repo | July 2024 | 2026-12-26 | 1 PDF (64 pages) |
| NIST Cybersecurity Framework 2.0 (CSWP 29) | https://nvlpubs.nist.gov/nistpubs/CSWP/NIST.CSWP.29.pdf | Cover states available free of charge; not redistributed in this repo | February 26, 2024 | 2026-12-26 | 1 PDF (32 pages) |
| NIST SSDF (SP 800-218) | https://doi.org/10.6028/NIST.SP.800-218 | Cover states available free of charge; not redistributed in this repo | Version 1.1 (February 2022) | 2026-12-26 | 1 PDF (36 pages) |

### Git policy
Raw files live in data/raw/ and are git-ignored. The repo commits only a corpus manifest and a download script, so anyone can rebuild the same corpus.

### Known limits
- English-only, and tied to one snapshot of the FastAPI docs.
- Some FastAPI pages contain include markers that point to code files not downloaded. They are stripped during cleaning.
- Evaluation scores apply only to this corpus and should not be generalized.
- NIST states AI RMF 1.0 is being revised, so the version here is a snapshot.

## D-002: Development environment (2026-12-26)

**Decision:** Target an Apple M5 MacBook (arm64) with Python 3.11.18. Everything must also run on CPU only.

**Why:** This is the owner's laptop. CPU-only keeps the project portable to CI runners and Cloud Run, which have no GPU.

## D-003: uv for environments and locking (2026-12-26)

**Decision:** Use uv (0.14) to manage `.venv`. Direct dependencies are pinned exactly in `pyproject.toml`, and `uv.lock` pins the full tree. `make setup` runs `uv sync --frozen`.

**Why:** The existing `.venv` was already created by uv. The lock file gives the same install on a fresh clone, in CI and in Docker, and uv is fast enough that CI does not need extra caching tricks.

## D-004: Add dependencies per phase (2026-12-26)

**Decision:** Phase 0 pins only what it uses (FastAPI, Uvicorn, Pydantic, pydantic-settings, plus pytest, pytest-cov, ruff, pre-commit and httpx2 for development). Each later phase adds and pins its own libraries.

**Why:** Pinning the whole stack up front would mean guessing versions for code that does not exist yet, and would make every CI run install heavy packages (torch, ChromaDB) that the current phase does not need.

## D-005: httpx2 for the test client (2026-12-26)

**Decision:** Use `httpx2` rather than `httpx` as the test client backend.

**Why:** Starlette marks `httpx` with its test client as deprecated and recommends `httpx2`.

## D-006: Default LLM model (2026-12-26)

**Decision:** `.env.example` and the settings default use `claude-haiku-5-5` for development. A stronger model will answer and judge in Phase 6 evaluation, chosen there.

**Why:** The spec asks for a small, fast model during development. The model is read from `LLM_MODEL`, so changing it needs no code change.

## D-007: Corpus manifest and download script (2026-12-26)

**Decision:** `scripts/corpus_manifest.json` pins the FastAPI docs to commit `a2041abb…` (the `tutorial` and `deployment` folders) and lists each NIST PDF with its DOI, direct URL and SHA-256. `scripts/download_corpus.py` downloads missing files, then verifies the FastAPI file count and every PDF checksum. A PDF that cannot be downloaded can be placed in `data/raw/nist/` by hand and checked with `--verify`.

**Why:** The raw files are not redistributed (D-001), so the repo needs a reproducible way to rebuild exactly the same corpus. Checksums catch a silently changed edition. The two DOIs resolve to nvlpubs.nist.gov URLs, which are recorded directly. NIST's server rejects requests without a user agent, so the script sends one.

## D-008: One Document per section or page (2026-12-26)

**Decision:** Loaders split Markdown and HTML into one `Document` per heading section, and PDFs into one per page. A text file is one `Document`. All units of a file share its `doc_id` (hash of the path) and `content_hash` (hash of the file's bytes).

**Why:** `section` and `page` are only meaningful per unit, and citations need both. Sharing `doc_id` and `content_hash` lets ingestion skip or replace a file as a whole. Phase 2 chunking splits units further if they are too long.

## D-009: Cleaning rules (2026-12-26)

**Decision:** FastAPI include markers (`{* … *}`) and wrapper `<div>` lines are removed, heading anchors (`{ #id }`) become URL fragments, admonitions and tabs (`/// tip`, `//// tab | Python`) become a short label line, and `<abbr>` becomes "text (title)". Fenced code blocks are never changed. In PDFs, lines that appear among the top or bottom three lines of at least half the pages (digits masked, so page numbers match) are removed as headers and footers.

**Why:** The markers point to code files that are not in the corpus, and the markup means nothing outside the docs site. Masking digits catches "Page 6" and bare page numbers without a list of patterns per PDF.

## D-010: Citation URLs and PDF sections (2026-12-26)

**Decision:** FastAPI sections link to the docs site with the heading anchor (for example `https://fastapi.tiangolo.com/tutorial/query-params/#defaults`). PDF pages link to the PDF URL with `#page=N`, 1-based. A PDF page's `section` comes from the PDF's bookmarks: the first bookmark that starts on the page, or else the latest one before it.

**Why:** These are the links a reader would actually open. Bookmarks are written by the publisher and are more reliable than guessing headings from font sizes.

**Known limit:** The section is per page. A page where a new section starts partway down is filed under that section, even though its first lines belong to the previous one (for example AI 600-1 page 11).

## D-011: Document registry until the vector store exists (2026-12-26)

**Decision:** Ingestion records each file's `doc_id`, `content_hash`, type, title, unit count and character count in `data/index/documents.json`. Incremental mode skips files whose hash is unchanged, re-loads changed files, and drops files that disappeared. The pipeline calls an `on_remove(doc_id)` hook before re-adding a changed file or after a file disappears. Full mode re-loads everything.

**Why:** Phase 2 adds chunks and Chroma. The hook is where it will delete a file's old chunks before writing new ones. The registry has sorted keys and no timestamps, so a run that changes nothing leaves it byte-identical, which makes idempotency easy to test.

## D-012: Cleaning version 2 (2026-12-27)

**Decision:** A spot-check against the raw files led to five changes to the cleaning rules in D-009:

1. In `console` code blocks only, terminal-rendering tags (`<font>`, `<span>`, `<u>`, `<b>` and similar) are removed and HTML entities decoded. Every other code block stays byte-identical to the source.
2. PDF text, bookmark titles and the PDF title are normalized with Unicode NFKC, which turns ligature glyphs (ﬁ, ﬀ, ﬂ, ﬃ) into plain letters. Markdown is not normalized.
3. `<abbr>` and `<dfn>` titles are expanded whether they use double or single quotes.
4. Section names and titles drop `*` and backticks. The heading line inside the text keeps its Markdown.
5. HTML left in Markdown prose becomes plain text: tables become `a | b` rows joined by `; ` (so a table inside a Markdown table cell stays on one line), `<code>` becomes backticks, links become Markdown links, `<img>` keeps non-empty alt text and is otherwise dropped, `<details>` and `<summary>` keep their text, and entities are decoded. Inline backtick code is never changed.

The title of a Markdown file now comes from its first `#` heading even when that section has no text of its own. Before, two files (`manually.md`, `body-updates.md`) were titled with their filename.

`CLEANING_VERSION` (now 2) is stored in each registry entry. Incremental ingestion treats a file as unchanged only when both its content hash and its cleaning version match, so changing the rules reprocesses every file once.

**Why:** Console markup made up most of some units, which wastes tokens and adds noise to embeddings. Ligatures stopped words like "difficulty" from matching a search. Without the version, incremental mode would have kept text cleaned by the old rules.

**Known limit:** The six-heading gap noted in the Phase 1 check remains on purpose: headings with no text of their own are dropped as units, but they stay in the section path of the units below them.
