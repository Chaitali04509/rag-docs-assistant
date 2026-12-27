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
make ingest            # load and clean; MODE=full to rebuild from scratch
```

Copy `.env.example` to `.env` and fill in the keys before using features that call the LLM.
