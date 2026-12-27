"""Registry of ingested files, keyed by source path, for incremental ingestion.

Phase 2 adds chunks and a vector store; until then this file is the record of
what has been ingested and with which content_hash.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

REGISTRY_VERSION = 1


@dataclass(frozen=True)
class RegistryEntry:
    doc_id: str
    content_hash: str
    file_type: str
    title: str
    units: int  # sections for md/html, pages for pdf
    chars: int
    # Entries written before cleaning was versioned load as 0, so they are reprocessed.
    cleaning_version: int = 0
    chunks: int = 0


class Registry:
    def __init__(self, path: Path, entries: dict[str, RegistryEntry] | None = None) -> None:
        self.path = path
        self.entries: dict[str, RegistryEntry] = entries or {}

    @classmethod
    def load(cls, path: Path) -> Registry:
        if not path.exists():
            return cls(path)
        raw = json.loads(path.read_text())
        entries = {src: RegistryEntry(**fields) for src, fields in raw["documents"].items()}
        return cls(path, entries)

    def save(self) -> None:
        # Sorted keys and no timestamps keep the file byte-identical across no-op runs.
        payload = {
            "version": REGISTRY_VERSION,
            "documents": {src: asdict(self.entries[src]) for src in sorted(self.entries)},
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
