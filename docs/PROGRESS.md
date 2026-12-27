# Progress

## Environment

- Laptop: Apple M5 MacBook (arm64). Everything must run on CPU.
- Python 3.11.18 in `.venv`, managed by uv 0.14.

## Log

### 2026-12-26: Phase 0 (project setup)

Done:
- Repo scaffold following the layout in `docs/BUILD_SPEC.md`.
- `pyproject.toml` with pinned dependencies and `uv.lock`.
- `Makefile` with `setup`, `run`, `test`, `lint`, `ingest`, `eval` and `docker-build`. The last three fail with a message naming the phase that implements them.
- `.env.example` and `app/config.py` (pydantic-settings).
- pre-commit with ruff, and a GitHub Actions CI workflow that runs lint and tests on every pull request.
- `GET /health` with a test.
- Branch protection on `main`: pull request required, `lint-and-test` must pass, applies to admins, no force pushes.
- `make setup && make test` verified on a fresh clone; CI green on PR #1.

PR #1 merged on 2026-12-26; the owner confirmed the Phase 0 exit criteria.

### 2026-12-26: Phase 1 (ingestion)

Done:
- `scripts/corpus_manifest.json` pins the FastAPI commit and the SHA-256 of each NIST PDF. `scripts/download_corpus.py` downloads what is missing and verifies everything (`--verify` works offline). A fresh download in an empty folder came out identical to the local corpus.
- Loaders for `.md`, `.html`, `.pdf` and `.txt` in `app/ingest/loaders.py`, with cleaning in `app/ingest/cleaning.py`.
- Idempotent ingestion keyed by `content_hash`, with a registry in `data/index/documents.json` (git-ignored).
- `python -m app.ingest --path data/raw --mode full|incremental` (also `make ingest`, `make ingest MODE=full`).
- Tests on tiny fixtures only; the PDF fixture is generated in the test run.

Spot-check and cleaning v2 (2026-12-27): comparing cleaned units with the raw files found leftover HTML in console blocks and prose, PDF ligatures (ﬁ, ﬀ, ﬂ, ﬃ), `<dfn>` titles in single quotes, Markdown in section names, and two files titled by filename because their H1 was followed directly by an H2. All fixed (D-012), with a fixture test for each. `CLEANING_VERSION` is now 2.

Full-corpus run after the fixes:

| Type | Files | Units | Characters |
| --- | --- | --- | --- |
| md | 60 | 619 | 358,016 |
| pdf | 4 | 180 | 431,379 |
| total | 64 | 799 | 789,395 |

Units are sections for Markdown and pages for PDFs. The first incremental run after the version bump reprocessed all 64 files; the second reported 64 unchanged and left the registry byte-identical.

Whole-corpus checks after the fixes:
- No unit contains any of 27 leftover patterns (site markers, HTML tags, HTML entities, ligature characters).
- All 808 lines in the 209 fenced code blocks match the raw files: the 172 non-console blocks byte-for-byte, the 37 console blocks after tag stripping and entity decoding.
- PDF unit counts and page numbers are unchanged (48, 64, 32, 36 pages, numbered from 1). NFKC changed only the 402 ligature characters, all in AI 600-1.
- Every raw prose line survives except 6 headings with no text of their own (kept in the section path).

Next step: Phase 2 (chunking, embeddings, vector store), once the owner confirms the Phase 1 exit criteria.
