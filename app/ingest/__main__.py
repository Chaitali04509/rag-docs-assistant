"""Command line entry point: python -m app.ingest --path data/raw --mode full|incremental."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from app.config import get_settings
from app.ingest.pipeline import Mode, run_ingest, summary_table
from app.ingest.registry import Registry
from app.ingest.sources import SourceCatalog


def main(argv: list[str] | None = None) -> int:
    settings = get_settings()
    parser = argparse.ArgumentParser(prog="python -m app.ingest", description=__doc__)
    parser.add_argument("--path", type=Path, default=Path("data/raw"), help="folder to ingest")
    parser.add_argument("--mode", choices=[m.value for m in Mode], default=Mode.INCREMENTAL.value)
    parser.add_argument(
        "--registry", type=Path, default=Path(settings.index_dir) / "documents.json"
    )
    parser.add_argument("--manifest", type=Path, default=Path(settings.corpus_manifest))
    args = parser.parse_args(argv)

    if not args.path.is_dir():
        print(f"Not a folder: {args.path}", file=sys.stderr)
        return 2

    registry = Registry.load(args.registry)
    report = run_ingest(
        args.path, registry, Mode(args.mode), SourceCatalog.from_manifest(args.manifest)
    )
    print(summary_table(registry, report))
    print(f"Registry: {args.registry}")
    return 1 if report.errors else 0


if __name__ == "__main__":
    sys.exit(main())
