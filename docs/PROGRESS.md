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

Still to do before Phase 0 is closed:
- Merge PR #1.

Next step: Phase 1 (ingestion), once the owner confirms the Phase 0 exit criteria.
