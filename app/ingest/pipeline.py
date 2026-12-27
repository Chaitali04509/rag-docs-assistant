"""Ingest a folder of documents, skipping files whose content_hash has not changed."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from app.ingest.cleaning import CLEANING_VERSION
from app.ingest.loaders import LOADERS, load_file
from app.ingest.models import Document, make_content_hash, make_doc_id
from app.ingest.registry import Registry, RegistryEntry
from app.ingest.sources import SourceCatalog

logger = logging.getLogger(__name__)


class Mode(StrEnum):
    FULL = "full"
    INCREMENTAL = "incremental"


class Status(StrEnum):
    NEW = "new"
    CHANGED = "changed"
    UNCHANGED = "unchanged"
    REPROCESSED = "reprocessed"  # content unchanged; full mode or new cleaning version
    REMOVED = "removed"
    FAILED = "failed"


@dataclass
class IngestReport:
    statuses: dict[str, Status] = field(default_factory=dict)  # source_path -> status
    errors: dict[str, str] = field(default_factory=dict)
    documents: list[Document] = field(default_factory=list)  # loaded in this run

    def count(self, status: Status) -> int:
        return sum(1 for s in self.statuses.values() if s == status)


def discover(root: Path) -> list[Path]:
    """Supported files under root, sorted, skipping hidden files and folders."""
    return sorted(
        p
        for p in root.rglob("*")
        if p.is_file()
        and p.suffix.lower() in LOADERS
        and not any(part.startswith(".") for part in p.relative_to(root).parts)
    )


def to_source_path(path: Path) -> str:
    """Path relative to the working directory when possible, so ids do not depend on the machine."""
    resolved = path.resolve()
    try:
        return resolved.relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        return resolved.as_posix()


def run_ingest(
    root: Path,
    registry: Registry,
    mode: Mode = Mode.INCREMENTAL,
    catalog: SourceCatalog | None = None,
    on_remove: Callable[[str], None] | None = None,
    on_documents: Callable[[list[Document]], int] | None = None,
) -> IngestReport:
    """Ingest every supported file under root and update the registry.

    For each new or changed file, on_remove(doc_id) deletes its old chunks first, then
    on_documents(docs) chunks and indexes the new version and returns the chunk count.
    on_remove is also called when a file disappears. The registry records a file only
    after both succeed, so a failed file is retried on the next run.
    """
    catalog = catalog or SourceCatalog()
    remove = on_remove or (lambda _doc_id: None)
    index = on_documents or (lambda _docs: 0)
    report = IngestReport()
    seen: set[str] = set()

    for path in discover(root):
        source_path = to_source_path(path)
        seen.add(source_path)
        content_hash = make_content_hash(path.read_bytes())
        previous = registry.entries.get(source_path)
        # A file is unchanged only if its bytes and the cleaning rules are both the same.
        unchanged = (
            previous is not None
            and previous.content_hash == content_hash
            and previous.cleaning_version == CLEANING_VERSION
        )
        if mode == Mode.INCREMENTAL and unchanged:
            report.statuses[source_path] = Status.UNCHANGED
            continue

        base_url, title = catalog.lookup(path)
        try:
            docs = load_file(path, source_path, base_url, title)
        except Exception as exc:  # noqa: BLE001 - one bad file must not stop the run
            logger.warning("Failed to load %s: %s", source_path, exc)
            report.statuses[source_path] = Status.FAILED
            report.errors[source_path] = f"{type(exc).__name__}: {exc}"
            continue

        try:
            if previous is not None:
                remove(previous.doc_id)
            n_chunks = index(docs)
        except Exception as exc:  # noqa: BLE001 - one bad file must not stop the run
            logger.warning("Failed to index %s: %s", source_path, exc)
            report.statuses[source_path] = Status.FAILED
            report.errors[source_path] = f"{type(exc).__name__}: {exc}"
            # Its old chunks may already be gone; forgetting the file forces a retry.
            registry.entries.pop(source_path, None)
            continue

        registry.entries[source_path] = RegistryEntry(
            doc_id=make_doc_id(source_path),
            content_hash=content_hash,
            file_type=path.suffix.lower().lstrip("."),
            title=docs[0].title if docs else path.stem,
            units=len(docs),
            chars=sum(len(d.text) for d in docs),
            cleaning_version=CLEANING_VERSION,
            chunks=n_chunks,
        )
        report.documents.extend(docs)
        if previous is None:
            report.statuses[source_path] = Status.NEW
        elif previous.content_hash == content_hash:
            # Same bytes: full mode, or the cleaning rules changed.
            report.statuses[source_path] = Status.REPROCESSED
        else:
            report.statuses[source_path] = Status.CHANGED

    root_prefix = to_source_path(root).rstrip("/") + "/"
    for source_path in list(registry.entries):
        if source_path.startswith(root_prefix) and source_path not in seen:
            remove(registry.entries.pop(source_path).doc_id)
            report.statuses[source_path] = Status.REMOVED

    registry.save()
    return report


def summary_table(registry: Registry, report: IngestReport) -> str:
    """Files, units, chunks and characters by file type for the whole registry."""
    totals: dict[str, list[int]] = {}
    for entry in registry.entries.values():
        row = totals.setdefault(entry.file_type, [0, 0, 0, 0])
        row[0] += 1
        row[1] += entry.units
        row[2] += entry.chunks
        row[3] += entry.chars

    header = f"{'Type':<6} {'Files':>6} {'Units':>7} {'Chunks':>7} {'Characters':>12}"
    lines = [header, "-" * len(header)]
    for file_type in sorted(totals):
        files, units, chunks, chars = totals[file_type]
        lines.append(f"{file_type:<6} {files:>6} {units:>7} {chunks:>7} {chars:>12,}")
    sums = [sum(r[i] for r in totals.values()) for i in range(4)]
    lines.append("-" * len(header))
    lines.append(f"{'total':<6} {sums[0]:>6} {sums[1]:>7} {sums[2]:>7} {sums[3]:>12,}")
    lines.append("Units: sections for md/html, pages for pdf, one per txt file.")

    run = ", ".join(f"{s.value} {report.count(s)}" for s in Status if report.count(s))
    lines.append(f"This run: {run or 'no files found'}")
    for source_path, error in report.errors.items():
        lines.append(f"  FAILED {source_path}: {error}")
    return "\n".join(lines)
