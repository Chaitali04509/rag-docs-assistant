# rag-docs-assistant

A document Q&A assistant (RAG) over the FastAPI docs and public NIST standards. It answers with citations and reports a measured accuracy score. Work in progress: see [docs/PROGRESS.md](docs/PROGRESS.md).

## Quick start

Requires [uv](https://docs.astral.sh/uv/) and Python 3.11.

```bash
make setup   # create .venv and install pinned dependencies
make test    # run tests
make run     # start the API on http://localhost:8000 (try /health)
```

To build the corpus (not redistributed in this repo; see [docs/DECISIONS.md](docs/DECISIONS.md)):

```bash
make download-corpus   # fetch pinned files into data/raw/ and verify checksums
make ingest            # load, clean, chunk, embed and index; MODE=full to rebuild
make inspect           # chunk sizes, samples and top results for the seed questions
make compare           # retrieval modes side by side on the seed questions
```

Copy `.env.example` to `.env` and fill in the keys before using features that call the LLM.

## Limitations

- **No code examples from the FastAPI docs.** Many FastAPI pages pull their code from separate `docs_src` files through include markers (`{* … *}`). Those files are not part of the corpus, so the markers are removed during cleaning and some chunks refer to "the example above" without it. The prose still answers most questions, but answers that would quote code are thinner. Resolving the includes is an option if the Phase 6 failure analysis shows it matters.
- **Some NIST chunks are reference tables.** Parts of SP 800-218 are lists of cross-reference IDs (ISO, OWASP and similar mappings) with no explanatory text, and they can rank for SSDF-related queries.
