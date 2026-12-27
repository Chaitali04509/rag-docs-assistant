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

## D-013: Chunk sizes in model tokens (2026-12-27)

**Decision:** Chunks are measured with the embedding model's own tokenizer, counting the `[CLS]` and `[SEP]` tokens. `BAAI/bge-small-en-v1.5` reports `max_seq_length` = 512 when loaded (dimension 384). Packing stops at 400 tokens, the hard cap is 450 tokens including the title and section prefix, short units are merged up to about 150 tokens, and chunks split from one unit overlap by up to 50 tokens. All four values are settings (`CHUNK_MAX_TOKENS`, `CHUNK_CAP_TOKENS`, `CHUNK_MIN_TOKENS`, `CHUNK_OVERLAP_TOKENS`), and the indexer refuses a cap above the model's limit.

**Why:** The model silently truncates anything past 512 tokens, so the end of an over-long chunk would never be searchable. The spec's original 500-800 token target would have produced 346 chunks on this corpus, 240 of them over the limit. The 50-token margin under 512 absorbs small tokenizer differences.

**Result on the corpus:** 689 chunks (354 Markdown, 180 PDF pages giving 335), median 332 tokens, maximum 450, none over the cap. 175 chunks combine several units. 30 stay under 150 tokens because both neighbours were too close to the cap to absorb them.

**Phase 6 note:** The chunk-size experiment must stay under the model limit, for example 200, 350 and 450 tokens, instead of the spec's 300/600/900.

## D-014: How chunks are formed (2026-12-27)

**Decision:** Each loader unit (a Markdown section or a PDF page) is split on paragraph boundaries, or on line boundaries for PDF pages and tables. A paragraph that is still too long is split by sentences, then words. A fenced code block is never split unless it alone exceeds the cap. It is then split on line boundaries, each part keeps its fences, and the chunk is flagged `split_code` (none on this corpus). Overlap carries trailing prose (whole paragraphs or final sentences), never code. A short whole unit merges into its neighbour (another short unit or a piece of a split unit) if the result stays under the cap. A merged chunk keeps the first unit's `section`, `url` and `page`, plus `section_end` and `page_end`. Citations use `page` (the first page).

Each chunk starts with the document title and its section path. It carries `doc_id`, `source_path`, `title`, `section`, `page`, `url`, `content_hash` and `cleaning_version`. Its id is `<doc_id>-<index>-<hash of text>`, which is identical across rebuilds (checked: two full rebuilds and an incremental run gave the same 689 ids).

**Why:** Paragraph and line boundaries keep sentences, table rows and code intact. The title prefix gives every chunk context even when it is retrieved alone. Merging removes fragments like "First import `Cookie`:" that carry almost no meaning on their own.

## D-015: Embeddings and vector store (2026-12-27)

**Decision:** sentence-transformers encodes in batches of 32 with normalized vectors, on CUDA, then Apple MPS, then CPU (`EMBED_DEVICE` overrides). Queries get BGE's recommended instruction ("Represent this sentence for searching relevant passages: "); chunks do not. Chroma stores chunks in a persistent collection with cosine distance; the score shown is 1 − distance. The collection records the embedding model's name, and opening it with a different model fails with a hint to rebuild. Indexing a file deletes its old chunks by `doc_id` first, then upserts by `chunk_id`. A full rebuild drops the collection. If the registry has entries but the index is empty, incremental mode switches to a full rebuild.

**Why:** Normalized vectors make cosine and dot product the same. The query instruction is how BGE models were trained for retrieval. Recording the model stops vectors from two different models being mixed in one index.

**Measured:** a full rebuild of the corpus takes about 15 seconds on the M5 (MPS); an incremental run with nothing changed takes about 3 seconds.

## D-016: CPU-only torch on Linux, and pinned ML libraries (2026-12-27)

**Decision:** `pyproject.toml` takes `torch` from PyTorch's CPU wheel index on Linux and from PyPI on macOS. torch 2.16.0, sentence-transformers 6.3.0 and chromadb 1.5.9 are pinned exactly.

**Why:** PyPI's default Linux torch wheel brings several GB of CUDA libraries that CI, Docker and Cloud Run never use. A plain `uv add` resolved sentence-transformers to 2.2.2 (and transformers 4.17), because it took the newest `tokenizers` first and backtracked. Asking for a current version resolves cleanly, so the versions are pinned explicitly.

**Tests:** CI uses a small fake embedder and never downloads a model. Three tests marked `slow` (`make test-slow`) load the real model and check the 512 limit, the 384 dimension, that no fixture chunk exceeds the cap, and that vectors are normalized.

## D-017: Table text and citation snippets (2026-12-27)

**Decision:** Converted HTML tables keep " | " between cells and "; " between rows, even where the table sits inside a Markdown table cell (`tutorial/metadata.md`). When the UI is built (Phase 5), citation snippets are shown as plain text, not rendered as Markdown.

**Why:** The embedding model and the LLM read pipes fine, and it is one table in one file. The only place the extra pipes could do harm is a Markdown renderer, where a pipe-heavy line could turn into a broken table, so the UI avoids rendering snippets.

## D-018: BM25 tokenizer and hybrid fusion (2026-12-27)

**Decision:** BM25 (rank_bm25 0.2.2, k1 1.5, b 0.75, Lucene idf per D-022) runs over the same chunk text that is embedded. The tokenizer lowercases and splits on whitespace and punctuation, but keeps identifiers whole: a run of letters and digits joined by `_`, `.` or `-` is one token. Each such identifier also adds its parts and, for dotted IDs, its dotted prefixes, so `allow_credentials` → `allow_credentials, allow, credentials` and `PW.4.1` → `pw.4.1, pw, 4, 1, pw.4`. A query for `PW.4` therefore matches chunks about PW.4.1 and PW.4.4, and `800-218` matches as one token. Hybrid mode fuses the vector and BM25 lists with Reciprocal Rank Fusion, `1 / (60 + rank)` summed over the lists, using 20 candidates from each method for any `k` up to 20, so a smaller `k` is always a prefix of a larger one. BM25 returns only chunks that share a term with the query and never pads with zero-score chunks. The tokenized corpus is cached in `data/index/bm25.json` with a fingerprint of the chunk ids; ingest rebuilds it, and loading rebuilds it if the index has changed.

**Why:** Plain word splitting breaks `allow_credentials` into two common words and `PW.4.1` into `pw`, `4` and `1`, so exact-identifier questions lose their strongest signal. Keeping the parts as well still matches prose like "allow credentials". RRF uses ranks only, so the very different score scales of cosine similarity and BM25 never need normalizing, and 60 is the constant from the original RRF paper, not a tuned value.

## D-019: BGE query instruction is a config option, on by default (2026-12-27)

**Decision:** `EMBED_QUERY_INSTRUCTION` controls the prefix added to queries before embedding. By default it is BGE's "Represent this sentence for searching relevant passages: "; an empty string turns it off. It is applied to queries only, never to chunks, so switching it needs no reindex. This refines D-015.

**Why:** The model card for bge-small-en-v1.5 recommends the instruction for short queries that retrieve passages, says it is for queries only, and says v1.5 shows only a "slight degradation" without it, suggesting the choice be made by results on the task.

**Smoke test (seed questions, not a tuning run):** with the instruction on, vector search has every expected source in the top 5 for all 9 answerable questions; with it off, 8 of 9 (the CSF 2.0 Core question misses PDF p.8). Hybrid has 8 of 9 either way, but misses different sides: on, the cross question loses `versions.md`; off, the CSF question loses p.8. The `versions.md` chunk that says to pin the fastapi version is raw vector rank 21 with the instruction and rank 5 without it. Ten questions cannot settle this, so the default stays as the model card recommends and the choice is measured in Phase 6 with the mode decision (D-020).

## D-020: Retrieval mode and reranker are chosen in Phase 6 on the frozen set (2026-12-27)

**Decision:** `RETRIEVAL_MODE` (vector, bm25, hybrid) and `RERANK` (cross-encoder/ms-marco-MiniLM-L-6-v2, rescoring the top 20 to the top 5) are config switches. The provisional defaults are hybrid, rerank off, `TOP_K` 5 and 20 candidates. They were set before any comparison was run. The final choice of mode, reranker and query instruction is made in Phase 6 on the frozen evaluation set. The 10 seed questions are the trusted core of that set; in Phase 3 they are only a smoke test (`scripts/compare_modes.py`), and no parameter is tuned to them.

**Reranker input length:** the cross-encoder's max_seq_length is 512, and its vocabulary is the same as bge's (30,522 tokens), so chunk token counts carry over. Over all 6,890 seed-question × chunk pairs, the longest input is 486 tokens and none is truncated. The seed questions are 18-37 tokens long; a 450-token chunk plus `[CLS]`/`[SEP]` separators leaves room for questions up to about 60 tokens. Phase 4 should cap question length with that in mind.

**Why:** Choosing on the same 10 questions used to judge the result would overfit to them and make the Phase 6 numbers meaningless.

## D-021: Near-duplicate collapse and per-query score logging (2026-12-27; collapse rule replaced by D-023)

**Decision:** After ranking (and reranking), if two hits are adjacent chunks of the same section of the same document (chunk index differs by 1), the lower-ranked one is dropped and its id is recorded in the higher hit's `collapsed` list, and the result is then cut to `k`. Every `RetrievedChunk` carries its text, all metadata, each method's score and rank, and the final score. Every query logs one JSON `retrieval` event with mode, rerank, k, the number returned, the query length (not its text), total and per-step latency, the top-1 score, the gap between top-1 and top-2, the number collapsed and the chunk ids. There is no score threshold or "no answer" cutoff yet.

**Why:** Adjacent chunks share 50 tokens of overlap and usually the same point, so two of them in a top 5 waste a slot. The top-1 score and gap are logged so Phase 6 can study an abstain rule with real data. The smoke test already shows that the RRF gap is nearly always 0.000-0.003 (fused scores are compressed), so any future threshold should use the vector or reranker score, not the RRF score.

## D-022: BM25 uses Lucene's idf; why the Q7 and Q8 BM25 misses happen (2026-12-27)

**Decision:** BM25 scores with Lucene's idf, `log(1 + (N - n + 0.5) / (n + 0.5))`, instead of rank_bm25's Okapi default.

**Why:** rank_bm25's BM25Okapi gives any term found in more than half the chunks a floor of 0.25 × the mean idf. On this corpus that gave "the" (in 663 of 689 chunks) an idf of 1.32, higher than "ai" (182 chunks, 1.02) or "generative" (122 chunks, 1.53). For the CSF 2.0 question, "the" was the largest single term in the scores of the top chunks. Lucene's idf (the Elasticsearch default) is always positive and falls as a term gets more common: "the" is now 0.04. There is no free parameter, so nothing was tuned. A test checks that idf falls with document frequency. In the seed-question smoke test, every expected-source result is unchanged in every mode.

**Diagnosis of the BM25 misses (read-only, before the fix):** no tokenization or indexing bug was found. Curly quotes are stripped (“Confabulation” → `confabulation`), case is folded, and the target chunks are indexed with the expected tokens.
- *Generative AI question ("confabulation", AI 600-1 p.10):* raw BM25 rank 7 before the fix, rank 15 after. "confabulation" is not rare here: it is in 22 chunks, because AI 600-1 tags many suggested actions with the risk name, while the question word "mean" is in only 10 chunks and so carries more weight. The answer chunk also never contains the token "ai": the document writes "GAI", and its title prefix spells out "Artificial Intelligence". "confabulations" and "confabulated" are separate tokens because there is no stemming. The title prefix does not dominate: it adds "generative" and "profile" to every AI 600-1 chunk, so those words barely separate chunks within that document. This is a legitimate lexical limit of BM25. Vector search ranks the chunk first, and hybrid keeps it first.
- *CSF 2.0 question (CSWP 29 p.8):* the p.8 chunk, which holds the list of the six Functions, ranks 3rd in BM25. It is then collapsed into the p.9 chunk at rank 2, the next chunk of the same section, which does not contain the list (D-021). The same collapse explains the hybrid + rerank miss and the hybrid miss with the instruction off. These misses are not legitimate retrieval failures. They come from the collapse rule: adjacent chunks share only the 50-token overlap, so they are usually not near-duplicates. The rule was replaced (D-023). *Correction:* with the instruction off, vector search ranks the p.8 chunk 6th even without any collapse, so that one miss is a genuine ranking result. The p.10 chunk also contains the list of the six Functions, although the seed question names only p.8.

## D-023: Drop only genuine duplicates, never neighbours (2026-12-27)

**Decision:** The adjacent-chunk collapse from D-021 is removed. Neighbouring chunks share only the 50-token overlap, so they complement each other rather than repeat each other, and the collapse had dropped the p.8 chunk that answers the CSF 2.0 question (D-022). The Retriever now drops a hit only if it duplicates a higher-ranked hit, whatever their positions: identical text, or more than `DEDUPE_OVERLAP` (default 0.9) shared tokens. Shared tokens are measured as a multiset Jaccard over the BM25 tokenizer's tokens: shared tokens divided by all tokens of both texts. The dropped id is listed in the kept hit's `duplicates`, and the log line counts them. Phase 4's context builder uses this same definition (`is_duplicate` in `app/retrieval/search.py`), so retrieval and context building agree on what a duplicate is.

**Why the Jaccard measure:** measuring shared tokens against only the longer or the shorter chunk would wrongly merge pages written from one template. `tutorial/header-param-models.md` and `tutorial/query-param-models.md` share 0.905 of the longer chunk's tokens, and five pairs exceed 0.9 when measured against the shorter chunk. Under Jaccard the highest pair in the corpus is 0.844 (that same template pair), and no chunks have identical text. On this corpus the rule therefore never fires; it is a safety net for repeated text.

**Smoke-test effect (seed questions; nothing tuned):** the CSF 2.0 question now finds p.8 in bm25, hybrid + rerank and hybrid without the instruction. The cross question with hybrid and the instruction off now loses `versions.md`, because three SP 800-218 p.21 chunks, once collapsed into one, now fill three slots. The evidence ranks for the PW.4.1 chunk are now its real ranks (bm25 and hybrid 3, vector 13, hybrid + rerank 11); before, it was credited at rank 1 through a collapsed neighbour.

**Phase 6 experiment:** neighbour expansion, which merges adjacent chunks of a hit into one context slot. It keeps complementary text together without spending extra slots, and it is measured on the frozen set alongside mode, reranker and query instruction (D-020).
