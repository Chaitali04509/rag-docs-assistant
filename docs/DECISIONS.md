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
