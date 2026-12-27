"""Download the pinned corpus into data/raw/ and verify it.

Usage:
    uv run python scripts/download_corpus.py            # download what is missing, verify all
    uv run python scripts/download_corpus.py --verify   # no network, only check what is on disk
    uv run python scripts/download_corpus.py --force    # re-download everything

FastAPI docs come from the commit pinned in corpus_manifest.json. NIST PDFs are
checked against their SHA-256. If a PDF cannot be downloaded, place it in
data/raw/nist/ by hand under the listed filename and run with --verify.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.request
from collections import Counter
from pathlib import Path

MANIFEST = Path(__file__).with_name("corpus_manifest.json")
# NIST's server rejects requests without a browser-like user agent.
USER_AGENT = "Mozilla/5.0 (compatible; rag-docs-assistant corpus downloader)"
TIMEOUT_S = 60


def fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
        return response.read()


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fastapi_paths(cfg: dict) -> list[str]:
    """List Markdown paths under the pinned subdirectories, relative to source_dir."""
    url = f"https://api.github.com/repos/{cfg['repo']}/git/trees/{cfg['commit']}?recursive=1"
    tree = json.loads(fetch(url))
    if tree.get("truncated"):
        raise RuntimeError("GitHub returned a truncated tree; cannot list files reliably")
    prefixes = tuple(f"{cfg['source_dir']}/{d}/" for d in cfg["subdirs"])
    paths = [
        item["path"].removeprefix(cfg["source_dir"] + "/")
        for item in tree["tree"]
        if item["type"] == "blob"
        and item["path"].startswith(prefixes)
        and item["path"].endswith(".md")
    ]
    return sorted(paths)


def sync_fastapi(cfg: dict, force: bool) -> bool:
    dest = Path(cfg["dest"])
    paths = fastapi_paths(cfg)
    raw_base = (
        f"https://raw.githubusercontent.com/{cfg['repo']}/{cfg['commit']}/{cfg['source_dir']}"
    )
    downloaded = 0
    for rel in paths:
        target = dest / rel
        if target.exists() and not force:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(fetch(f"{raw_base}/{rel}"))
        downloaded += 1
    print(f"FastAPI: {len(paths)} files at commit {cfg['commit'][:12]}, downloaded {downloaded}")
    return verify_fastapi_count(cfg)


def verify_fastapi_count(cfg: dict) -> bool:
    count = sum(1 for _ in Path(cfg["dest"]).rglob("*.md"))
    ok = count == cfg["expected_files"]
    status = "OK" if ok else f"MISMATCH (expected {cfg['expected_files']})"
    print(f"FastAPI: {count} Markdown files on disk: {status}")
    return ok


def sync_nist(cfg: dict, force: bool, offline: bool) -> bool:
    dest = Path(cfg["dest"])
    dest.mkdir(parents=True, exist_ok=True)
    all_ok = True
    for doc in cfg["documents"]:
        target = dest / doc["filename"]
        if not offline and (force or not target.exists()):
            try:
                target.write_bytes(fetch(doc["url"]))
            except OSError as exc:
                print(f"NIST {doc['id']}: download failed ({exc}).")
                print(f"  Download it from {doc['doi']} and save it as {target}")
        if not target.exists():
            print(f"NIST {doc['id']}: MISSING {target}")
            all_ok = False
            continue
        if sha256_of(target) == doc["sha256"]:
            print(f"NIST {doc['id']}: checksum OK")
        else:
            print(f"NIST {doc['id']}: CHECKSUM MISMATCH for {target} (a different edition?)")
            all_ok = False
    return all_ok


def print_counts(root: Path) -> None:
    counts = Counter(p.suffix.lower() or "(none)" for p in root.rglob("*") if p.is_file())
    print("\nFiles by type in", root)
    for suffix, n in sorted(counts.items()):
        print(f"  {suffix:8} {n}")
    print(f"  {'total':8} {sum(counts.values())}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--verify", action="store_true", help="no network; only check disk")
    parser.add_argument("--force", action="store_true", help="re-download files that already exist")
    args = parser.parse_args()

    manifest = json.loads(MANIFEST.read_text())
    if args.verify:
        ok = verify_fastapi_count(manifest["fastapi"])
    else:
        ok = sync_fastapi(manifest["fastapi"], args.force)
    ok = sync_nist(manifest["nist"], args.force, offline=args.verify) and ok

    print_counts(Path("data/raw"))
    if not ok:
        print("\nCorpus is incomplete or does not match the manifest.")
        return 1
    print("\nCorpus matches the manifest.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
