.PHONY: setup run test lint format ingest eval docker-build

# uv creates .venv and installs the exact versions in uv.lock.
setup:
	uv sync --frozen
	uv run pre-commit install

run:
	uv run uvicorn app.main:app --reload --port 8000

test:
	uv run pytest --cov --cov-report=term-missing

lint:
	uv run ruff check .
	uv run ruff format --check .

format:
	uv run ruff check --fix .
	uv run ruff format .

# Placeholders until the phase that implements them; they fail loudly instead of doing nothing.
ingest:
	@echo "make ingest is implemented in Phase 1" && exit 1

eval:
	@echo "make eval is implemented in Phase 6" && exit 1

docker-build:
	@echo "make docker-build is implemented in Phase 8" && exit 1
