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

PR #2 merged on 2026-12-27.

### 2026-12-27: Phase 2 (chunking, embeddings, vector store)

Done:
- `app/ingest/chunking.py`: token-based chunking with the model's tokenizer (max 400, cap 450 with prefix, min 150, overlap 50). See D-013 and D-014.
- `app/retrieval/embeddings.py` and `app/retrieval/vector_store.py`: normalized sentence-transformers embeddings (CUDA, then MPS, then CPU) in a persistent cosine Chroma collection.
- `app/ingest/indexer.py` implements the Phase 1 hook: a changed or removed file loses its old chunks before new ones are added. `python -m app.ingest` now chunks, embeds and stores.
- `scripts/inspect_index.py` (`make inspect`): sizes, histogram, random chunks and top results for the seed questions.
- torch (CPU-only on Linux), sentence-transformers and chromadb pinned (D-016). Tests use a fake embedder; `make test-slow` runs three tests against the real model.

Full rebuild: 689 chunks from 799 units, median 332 tokens, max 450, none over the cap or the 512 limit, no code block split. About 15 s on the M5. Chunk ids and the registry are identical across two full rebuilds and an incremental run.

Seed questions (vector search, top 3): the expected source appears for all 9 answerable questions. For the cross-document question only the SP 800-218 side appears, not `deployment/versions.md`. The unanswerable question's best score (0.700) is close to some answerable ones (0.742-0.745), so a fixed score threshold will not separate them by itself.

PR #3 merged on 2026-12-27.

### 2026-12-27: Phase 3 (retrieval)

Done:
- `app/retrieval/bm25.py`: BM25 with an identifier-preserving tokenizer, cached in `data/index/bm25.json` and rebuilt by ingest (D-018).
- `app/retrieval/search.py`: `Retriever` with vector, bm25 and hybrid (RRF, k=60) modes, an optional cross-encoder reranker (top 20 → top 5), removal of genuinely duplicated hits, and a JSON log line per query with latency, top-1 score and gap (D-020, D-021, D-023).
- `app/retrieval/rerank.py`, `app/retrieval/factory.py`, retrieval settings in `app/config.py`, and the query instruction as a config option (D-019).
- `scripts/compare_modes.py` (`make compare`): top 5 per mode for the seed questions, chunk-level evidence ranks, and instruction on/off.
- Tests: fusion on toy lists, k results per mode, empty queries, metadata, neighbours kept and duplicates dropped, rerank, logging, tokenizer cases, the BM25 cache, and query-only instruction. One slow test loads the real reranker.

Reranker input length: max 486 tokens over all seed-question × chunk pairs, limit 512, nothing truncated.

Smoke test on the seed questions (not tuning; the choice is made in Phase 6, D-020). Expected sources in the top 5, counting both sides of the two-source questions, out of 9 answerable questions (final, after D-022 and D-023): vector 9, bm25 7, hybrid 8, hybrid + rerank 8; with the instruction off, vector 8 and hybrid 8. Median latency on the M5 after model load: bm25 2 ms, vector 5 ms, hybrid 7 ms, hybrid + rerank 98 ms.

BM25 review before merge: switched to Lucene's idf, because rank_bm25's floor made very common words outweigh rarer ones (D-022). The adjacent-chunk collapse was dropping the CSF 2.0 answer chunk (p.8); it was replaced by a dedupe of genuinely duplicated text only (more than 90% shared tokens, D-023), which never fires on this corpus. Neighbour expansion is a Phase 6 experiment.

Next step: Phase 4 (generation), once the owner confirms the Phase 3 exit criteria.
