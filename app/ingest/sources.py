"""Look up citation URLs and titles for corpus files from scripts/corpus_manifest.json."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class SourceCatalog:
    fastapi_dir: Path | None = None
    fastapi_site: str | None = None
    pdfs: dict[str, tuple[str, str]] = field(default_factory=dict)  # filename -> (url, title)

    @classmethod
    def from_manifest(cls, manifest_path: Path) -> SourceCatalog:
        if not manifest_path.exists():
            return cls()
        manifest = json.loads(manifest_path.read_text())
        fastapi = manifest.get("fastapi", {})
        pdfs = {
            doc["filename"]: (doc["url"], doc["title"])
            for doc in manifest.get("nist", {}).get("documents", [])
        }
        return cls(
            fastapi_dir=Path(fastapi["dest"]).resolve() if "dest" in fastapi else None,
            fastapi_site=fastapi.get("site_url"),
            pdfs=pdfs,
        )

    def lookup(self, path: Path) -> tuple[str | None, str | None]:
        """Return (base URL, title override) for a file, or (None, None) if unknown."""
        if path.name in self.pdfs:
            return self.pdfs[path.name]
        if self.fastapi_dir and self.fastapi_site:
            try:
                rel = path.resolve().relative_to(self.fastapi_dir)
            except ValueError:
                return None, None
            # tutorial/cors.md -> /tutorial/cors/ and tutorial/index.md -> /tutorial/
            parts = list(rel.with_suffix("").parts)
            if parts and parts[-1] == "index":
                parts.pop()
            return f"{self.fastapi_site}/{'/'.join(parts)}/", None
        return None, None
