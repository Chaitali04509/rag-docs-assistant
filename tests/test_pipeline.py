from pathlib import Path

import pytest

from app.ingest.__main__ import main
from app.ingest.models import make_doc_id
from app.ingest.pipeline import Mode, Status, run_ingest
from app.ingest.registry import Registry


def ingest(root: Path, registry_path: Path, mode: Mode = Mode.INCREMENTAL, removed=None):
    registry = Registry.load(registry_path)
    callback = removed.append if removed is not None else None
    return run_ingest(root, registry, mode, on_remove=callback), registry


def test_first_run_ingests_every_supported_file(corpus: Path, tmp_path: Path) -> None:
    report, registry = ingest(corpus, tmp_path / "index/documents.json")
    assert report.count(Status.NEW) == 4
    assert {e.file_type for e in registry.entries.values()} == {"md", "html", "pdf", "txt"}
    assert (tmp_path / "index/documents.json").exists()


def test_second_incremental_run_changes_nothing(corpus: Path, tmp_path: Path) -> None:
    registry_path = tmp_path / "index/documents.json"
    ingest(corpus, registry_path)
    before = registry_path.read_bytes()

    removed: list[str] = []
    report, _ = ingest(corpus, registry_path, removed=removed)

    assert report.count(Status.UNCHANGED) == 4
    assert report.documents == []
    assert removed == []
    assert registry_path.read_bytes() == before


def test_changed_file_is_reloaded_and_old_version_removed(corpus: Path, tmp_path: Path) -> None:
    registry_path = tmp_path / "index/documents.json"
    ingest(corpus, registry_path)
    (corpus / "notes.txt").write_text("Rewritten notes\n")

    removed: list[str] = []
    report, registry = ingest(corpus, registry_path, removed=removed)

    assert report.statuses["raw/notes.txt"] == Status.CHANGED
    assert report.count(Status.UNCHANGED) == 3
    assert removed == [make_doc_id("raw/notes.txt")]
    assert [d.text for d in report.documents] == ["Rewritten notes"]
    assert registry.entries["raw/notes.txt"].title == "Rewritten notes"


def test_deleted_file_is_removed_from_registry(corpus: Path, tmp_path: Path) -> None:
    registry_path = tmp_path / "index/documents.json"
    ingest(corpus, registry_path)
    (corpus / "docs/page.html").unlink()

    removed: list[str] = []
    report, registry = ingest(corpus, registry_path, removed=removed)

    assert report.statuses["raw/docs/page.html"] == Status.REMOVED
    assert "raw/docs/page.html" not in registry.entries
    assert removed == [make_doc_id("raw/docs/page.html")]


def test_full_mode_reprocesses_everything(corpus: Path, tmp_path: Path) -> None:
    registry_path = tmp_path / "index/documents.json"
    ingest(corpus, registry_path)
    before = registry_path.read_bytes()

    removed: list[str] = []
    report, _ = ingest(corpus, registry_path, Mode.FULL, removed=removed)

    assert report.count(Status.REPROCESSED) == 4
    assert len(removed) == 4
    assert registry_path.read_bytes() == before


def test_bad_file_fails_alone(corpus: Path, tmp_path: Path) -> None:
    (corpus / "broken.pdf").write_bytes(b"not a pdf")
    report, registry = ingest(corpus, tmp_path / "index/documents.json")

    assert report.statuses["raw/broken.pdf"] == Status.FAILED
    assert "raw/broken.pdf" in report.errors
    assert "raw/broken.pdf" not in registry.entries
    assert report.count(Status.NEW) == 4


def test_cli_prints_summary(
    corpus: Path, tmp_path: Path, capsys: pytest.CaptureFixture, fake_embedder
) -> None:
    args = [
        "--path", str(corpus),
        "--registry", str(tmp_path / "reg.json"),
        "--chroma-dir", str(tmp_path / "chroma"),
    ]  # fmt: skip
    make = lambda: fake_embedder  # noqa: E731
    assert main([*args, "--mode", "full", "--manifest", str(tmp_path / "x.json")], make) == 0
    out = capsys.readouterr().out
    assert "Chunks" in out and "total" in out and "new 4" in out and "Index: " in out

    assert main([*args, "--mode", "incremental"], make) == 0
    assert "unchanged 4" in capsys.readouterr().out


def test_cli_rebuilds_when_index_is_missing(
    corpus: Path, tmp_path: Path, capsys: pytest.CaptureFixture, fake_embedder
) -> None:
    args = ["--path", str(corpus), "--registry", str(tmp_path / "reg.json"),
            "--chroma-dir", str(tmp_path / "chroma")]  # fmt: skip
    make = lambda: fake_embedder  # noqa: E731
    assert main(args, make) == 0
    capsys.readouterr()

    # Same registry, but an empty index folder (as if data/index/chroma were deleted).
    args[-1] = str(tmp_path / "empty-chroma")
    assert main(args, make) == 0
    out = capsys.readouterr().out
    assert "rebuilding from scratch" in out and "reprocessed 4" in out


def test_cli_rejects_missing_folder(tmp_path: Path, fake_embedder) -> None:
    assert main(["--path", str(tmp_path / "nope")], lambda: fake_embedder) == 2


def test_new_cleaning_version_reprocesses_then_settles(
    corpus: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.ingest import pipeline

    registry_path = tmp_path / "index/documents.json"
    monkeypatch.setattr(pipeline, "CLEANING_VERSION", 1)
    ingest(corpus, registry_path)

    monkeypatch.setattr(pipeline, "CLEANING_VERSION", 2)
    removed: list[str] = []
    report, registry = ingest(corpus, registry_path, removed=removed)
    assert report.count(Status.REPROCESSED) == 4
    assert len(removed) == 4
    assert {e.cleaning_version for e in registry.entries.values()} == {2}

    after = registry_path.read_bytes()
    report, _ = ingest(corpus, registry_path)
    assert report.count(Status.UNCHANGED) == 4
    assert registry_path.read_bytes() == after


def test_registry_entries_without_cleaning_version_are_reprocessed(
    corpus: Path, tmp_path: Path
) -> None:
    import json

    registry_path = tmp_path / "index/documents.json"
    ingest(corpus, registry_path)
    data = json.loads(registry_path.read_text())
    for entry in data["documents"].values():
        del entry["cleaning_version"]  # a registry written before versioning
    registry_path.write_text(json.dumps(data))

    report, _ = ingest(corpus, registry_path)
    assert report.count(Status.REPROCESSED) == 4
