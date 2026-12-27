"""Inspect the Chroma index: sizes, sample chunks, and top results for the seed questions.

Usage: uv run python scripts/inspect_index.py [--seed 42] [--k 3]
Build the index first with `make ingest`.
"""

from __future__ import annotations

import argparse
import random
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import chunking_config, get_settings  # noqa: E402
from app.ingest.chunking import ChunkingConfig, chunk_document  # noqa: E402
from app.ingest.cleaning import CLEANING_VERSION  # noqa: E402
from app.ingest.loaders import LOADERS, load_file  # noqa: E402
from app.ingest.sources import SourceCatalog  # noqa: E402
from app.retrieval.embeddings import SentenceTransformerEmbedder  # noqa: E402
from app.retrieval.vector_store import SearchResult, VectorStore  # noqa: E402

SEED_FILE = Path("eval/seed_questions.txt")
EXPECTATIONS = {
    "cross": (
        "Expect chunks from both sources: deployment/versions.md (pin the fastapi version) "
        "and SP 800-218 PW.4 (PDF p.21-22). Vector search alone may surface only one side; "
        "Phase 3 hybrid retrieval and Phase 6 evaluation measure this properly."
    ),
    "unanswerable": (
        "Expect no chunk that answers it: the corpus never mentions rate limiting or HTTP "
        "429. Top hits should be loosely related (middleware, dependencies, errors) with "
        "lower scores than the answerable questions, and the LLM should decline."
    ),
}


def histogram(values: list[int], width: int = 50, top: int = 450) -> list[str]:
    buckets = Counter(min(v // width, top // width - 1) for v in values)
    peak = max(buckets.values())
    lines = []
    for b in range(top // width):
        lo, hi = b * width, (b + 1) * width - 1
        n = buckets.get(b, 0)
        lines.append(f"  {lo:>3}-{hi:<3} {n:>4} {'#' * round(40 * n / peak)}")
    return lines


def parse_seed_questions(path: Path) -> list[tuple[str, str, str]]:
    rows = []
    for line in path.read_text().splitlines():
        if line.strip() and not line.startswith("#"):
            category, question, source = (p.strip() for p in line.split(" | ", 2))
            rows.append((category, question, source))
    return rows


def expected_hit(source: str, result: SearchResult) -> bool:
    """Does a result come from a file (or PDF and page) named in the seed source field?"""
    meta = result.metadata
    for path in re.findall(r"(?:tutorial|deployment)/[\w/\-]+\.md", source):
        if meta["source_path"].endswith(path):
            return True
    for doc in re.findall(r"(?:AI \d+-\d|CSWP \d+|SP 800-\d+)", source):
        if doc.replace(" ", ".") not in meta["source_path"]:
            continue
        pages = [int(p) for p in re.findall(r"p\.(\d+)", source)]
        pages += [int(b) for a, b in re.findall(r"p\.(\d+)-(\d+)", source)]
        start, end = meta.get("page", 0), meta.get("page_end", meta.get("page", 0))
        if not pages or any(start <= p <= end for p in pages):
            return True
    return False


def location(meta: dict) -> str:
    path = meta["source_path"].removeprefix("data/raw/")
    if "page" in meta:
        end = meta.get("page_end", meta["page"])
        pages = f"p.{meta['page']}" + (f"-{end}" if end != meta["page"] else "")
        return f"{path} {pages}"
    return f"{path} [{meta.get('section', '')}]"


def old_target_truncations(count_tokens, limit: int) -> tuple[int, int]:
    """Chunk the corpus with the spec's original 500-800 token target, for the record."""
    old = ChunkingConfig(max_tokens=800, cap_tokens=800, min_tokens=500, overlap_tokens=100)
    catalog = SourceCatalog.from_manifest(Path(get_settings().corpus_manifest))
    total = over = 0
    for path in sorted(Path("data/raw").rglob("*")):
        if path.suffix.lower() not in LOADERS:
            continue
        url, title = catalog.lookup(path)
        chunks = chunk_document(load_file(path, str(path), url, title), count_tokens, old,
                                CLEANING_VERSION)  # fmt: skip
        total += len(chunks)
        over += sum(c.token_count > limit for c in chunks)
    return total, over


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42, help="seed for the random sample")
    parser.add_argument("--k", type=int, default=3, help="results per seed question")
    args = parser.parse_args()

    settings = get_settings()
    embedder = SentenceTransformerEmbedder(settings.embed_model, settings.embed_device)
    store = VectorStore(settings.chroma_dir, embedder, settings.collection)
    data = store.collection.get(include=["documents", "metadatas"])
    if not data["ids"]:
        print("Index is empty. Run `make ingest` first.")
        return 1
    metas = data["metadatas"]
    tokens = [m["token_count"] for m in metas]
    config = chunking_config(settings)

    print(f"Model: {embedder.model_name} (max_seq_length {embedder.max_seq_length}, "
          f"dimension {embedder.dimension}, device {embedder.device})")  # fmt: skip
    print(f"Chunking: max {config.max_tokens}, cap {config.cap_tokens}, "
          f"min {config.min_tokens}, overlap {config.overlap_tokens} tokens")  # fmt: skip
    print(f"\nChunks: {len(tokens)}  "
          f"(md {sum(m['file_type'] == 'md' for m in metas)}, "
          f"pdf {sum(m['file_type'] == 'pdf' for m in metas)})")  # fmt: skip
    print(f"Tokens per chunk: min {min(tokens)}, median {sorted(tokens)[len(tokens) // 2]}, "
          f"max {max(tokens)}; over cap {sum(t > config.cap_tokens for t in tokens)}, "
          f"over model limit {sum(t > embedder.max_seq_length for t in tokens)}")  # fmt: skip
    print(
        f"Merged from several units: {sum('section_end' in m for m in metas)}; "
        f"split_code: {sum(bool(m.get('split_code')) for m in metas)}; "
        f"under {config.min_tokens} tokens: {sum(t < config.min_tokens for t in tokens)}"
    )
    print("\nToken histogram (bucket, chunks):")
    print("\n".join(histogram(tokens)))

    total, over = old_target_truncations(embedder.count_tokens, embedder.max_seq_length)
    print(f"\nFor the record: the spec's original 500-800 token target would give {total} "
          f"chunks, {over} of them over the {embedder.max_seq_length}-token limit "
          f"(silently truncated when embedded).")  # fmt: skip

    print(f"\n{'=' * 80}\nFive random chunks (seed {args.seed})\n{'=' * 80}")
    for i in random.Random(args.seed).sample(range(len(data["ids"])), 5):
        m = metas[i]
        print(f"\n--- {data['ids'][i]} | {location(m)} | {m['token_count']} tokens")
        print(data["documents"][i])

    print(f"\n{'=' * 80}\nSeed questions: top {args.k} chunks\n{'=' * 80}")
    for n, (category, question, source) in enumerate(parse_seed_questions(SEED_FILE), 1):
        results = store.query(question, k=args.k)
        hit = any(expected_hit(source, r) for r in results)
        mark = "n/a" if source == "NONE" else ("expected source in top 3" if hit else "MISS")
        print(f"\nQ{n} [{category}] {question}\n    expected: {source}  -> {mark}")
        for rank, r in enumerate(results, 1):
            flag = "*" if source != "NONE" and expected_hit(source, r) else " "
            print(f"  {flag}{rank}. {r.score:.3f}  {location(r.metadata)}")
        if category in EXPECTATIONS:
            print(f"    note: {EXPECTATIONS[category]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
