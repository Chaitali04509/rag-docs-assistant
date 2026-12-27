"""Command line entry point: python -m app.ingest --path data/raw --mode full|incremental.

Loads and cleans every file, then chunks, embeds and stores new or changed files in
the Chroma index. Full mode rebuilds the index from scratch.
"""

from __future__ import annotations

import argparse
import sys
import time
from collections.abc import Callable
from pathlib import Path

from app.config import chunking_config, get_settings
from app.ingest.indexer import Indexer
from app.ingest.pipeline import Mode, run_ingest, summary_table
from app.ingest.registry import Registry
from app.ingest.sources import SourceCatalog
from app.retrieval.embeddings import Embedder
from app.retrieval.factory import load_bm25, make_embedder
from app.retrieval.vector_store import VectorStore


def default_embedder() -> Embedder:
    return make_embedder(get_settings())


def main(
    argv: list[str] | None = None, make_embedder: Callable[[], Embedder] = default_embedder
) -> int:
    settings = get_settings()
    parser = argparse.ArgumentParser(prog="python -m app.ingest", description=__doc__)
    parser.add_argument("--path", type=Path, default=Path("data/raw"), help="folder to ingest")
    parser.add_argument("--mode", choices=[m.value for m in Mode], default=Mode.INCREMENTAL.value)
    parser.add_argument(
        "--registry", type=Path, default=Path(settings.index_dir) / "documents.json"
    )
    parser.add_argument("--chroma-dir", type=Path, default=Path(settings.chroma_dir))
    parser.add_argument("--manifest", type=Path, default=Path(settings.corpus_manifest))
    args = parser.parse_args(argv)

    if not args.path.is_dir():
        print(f"Not a folder: {args.path}", file=sys.stderr)
        return 2

    started = time.perf_counter()
    registry = Registry.load(args.registry)
    store = VectorStore(args.chroma_dir, make_embedder(), settings.collection)
    indexer = Indexer(store, chunking_config(settings))

    mode = Mode(args.mode)
    if mode == Mode.INCREMENTAL and registry.entries and store.count() == 0:
        print("Index is empty but the registry is not; rebuilding from scratch.")
        mode = Mode.FULL
    if mode == Mode.FULL:
        store.reset()  # also drops chunks of files the registry no longer knows about

    report = run_ingest(
        args.path,
        registry,
        mode,
        SourceCatalog.from_manifest(args.manifest),
        on_remove=indexer.remove,
        on_documents=indexer.index,
    )
    # Keep the BM25 cache in step with the chunks (it rebuilds only if they changed).
    bm25 = load_bm25(store, Path(settings.bm25_path))
    print(summary_table(registry, report))
    print(f"BM25: {len(bm25.ids)} chunks in {settings.bm25_path}")
    elapsed = time.perf_counter() - started
    print(f"Index: {store.count()} chunks in {args.chroma_dir} ({elapsed:.1f} s)")
    print(f"Registry: {args.registry}")
    return 1 if report.errors else 0


if __name__ == "__main__":
    sys.exit(main())
