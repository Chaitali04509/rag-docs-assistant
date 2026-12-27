"""Offline checks for scripts/download_corpus.py; no network access."""

import hashlib
import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "scripts" / "download_corpus.py"
spec = importlib.util.spec_from_file_location("download_corpus", SCRIPT)
download_corpus = importlib.util.module_from_spec(spec)
spec.loader.exec_module(download_corpus)


def test_manifest_is_consistent() -> None:
    import json

    manifest = json.loads(download_corpus.MANIFEST.read_text())
    assert len(manifest["fastapi"]["commit"]) == 40
    for doc in manifest["nist"]["documents"]:
        assert len(doc["sha256"]) == 64
        assert doc["url"].endswith(doc["filename"])


def test_verify_accepts_matching_and_flags_mismatched_pdfs(tmp_path: Path) -> None:
    good, bad = tmp_path / "good.pdf", tmp_path / "bad.pdf"
    good.write_bytes(b"good")
    bad.write_bytes(b"tampered")
    cfg = {
        "dest": str(tmp_path),
        "documents": [
            {
                "id": "G",
                "filename": "good.pdf",
                "url": "",
                "doi": "",
                "sha256": hashlib.sha256(b"good").hexdigest(),
            },
        ],
    }
    assert download_corpus.sync_nist(cfg, force=False, offline=True)

    cfg["documents"].append(
        {"id": "B", "filename": "bad.pdf", "url": "", "doi": "", "sha256": "0" * 64}
    )
    assert not download_corpus.sync_nist(cfg, force=False, offline=True)


def test_fastapi_listing_filters_to_pinned_subdirs(monkeypatch: pytest.MonkeyPatch) -> None:
    tree = {
        "truncated": False,
        "tree": [
            {"type": "blob", "path": "docs/en/docs/tutorial/a.md"},
            {"type": "blob", "path": "docs/en/docs/tutorial/sub/b.md"},
            {"type": "blob", "path": "docs/en/docs/tutorial/img.png"},
            {"type": "blob", "path": "docs/en/docs/advanced/c.md"},
            {"type": "tree", "path": "docs/en/docs/deployment"},
        ],
    }
    import json

    monkeypatch.setattr(download_corpus, "fetch", lambda url: json.dumps(tree).encode())
    cfg = {
        "repo": "o/r",
        "commit": "c" * 40,
        "source_dir": "docs/en/docs",
        "subdirs": ["tutorial", "deployment"],
    }
    assert download_corpus.fastapi_paths(cfg) == ["tutorial/a.md", "tutorial/sub/b.md"]
