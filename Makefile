.PHONY: setup run test test-slow lint format ingest inspect compare download-corpus eval docker-build

# uv creates .venv and installs the exact versions in uv.lock.
setup:
	uv sync --frozen
	uv run pre-commit install

run:
	uv run uvicorn app.main:app --reload --port 8000

test:
	uv run pytest --cov --cov-report=term-missing

test-slow:
	uv run pytest -m slow

lint:
	uv run ruff check .
	uv run ruff format --check .

format:
	uv run ruff check --fix .
	uv run ruff format .

# Placeholders until the phase that implements them; they fail loudly instead of doing nothing.
# MODE=full rebuilds from scratch; the default only processes new or changed files.
MODE ?= incremental
ingest:
	uv run python -m app.ingest --path data/raw --mode $(MODE)

inspect:
	uv run python scripts/inspect_index.py

compare:
	uv run python scripts/compare_modes.py

download-corpus:
	uv run python scripts/download_corpus.py

eval:
	@echo "make eval is implemented in Phase 6" && exit 1

docker-build:
	@echo "make docker-build is implemented in Phase 8" && exit 1
