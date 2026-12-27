import json
from pathlib import Path

import pytest

from app.ingest.sources import SourceCatalog


@pytest.fixture
def catalog(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SourceCatalog:
    monkeypatch.chdir(tmp_path)
    manifest = {
        "fastapi": {"dest": "raw/fastapi_docs", "site_url": "https://fastapi.example"},
        "nist": {
            "documents": [
                {"filename": "STD.pdf", "url": "https://n.example/STD.pdf", "title": "Std"}
            ]
        },
    }
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest))
    return SourceCatalog.from_manifest(path)


def test_fastapi_paths_map_to_site_urls(catalog: SourceCatalog) -> None:
    base = Path("raw/fastapi_docs")
    assert catalog.lookup(base / "tutorial/cors.md") == (
        "https://fastapi.example/tutorial/cors/",
        None,
    )
    assert catalog.lookup(base / "tutorial/index.md") == ("https://fastapi.example/tutorial/", None)


def test_pdf_lookup_by_filename(catalog: SourceCatalog) -> None:
    assert catalog.lookup(Path("raw/nist/STD.pdf")) == ("https://n.example/STD.pdf", "Std")


def test_unknown_file_and_missing_manifest(catalog: SourceCatalog, tmp_path: Path) -> None:
    assert catalog.lookup(Path("elsewhere/a.md")) == (None, None)
    assert SourceCatalog.from_manifest(tmp_path / "absent.json").lookup(Path("a.md")) == (
        None,
        None,
    )
