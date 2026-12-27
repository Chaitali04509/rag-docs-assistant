"""Shared fixtures. Tests use only tiny files under tests/fixtures, never data/raw."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter

FIXTURES = Path(__file__).parent / "fixtures"

PDF_PAGES = [
    ["Sample Standard", "Cover page text", "Page 1"],
    ["Sample Standard v1", "1. Introduction", "The introduction explains scope.", "Page 2"],
    ["Sample Standard v1", "Scope continues on this page.", "2. Controls", "Page 3"],
    ["Sample Standard v1", "Control AC-1 requires access reviews.", "Page 4"],
]
PDF_OUTLINE = [("1. Introduction", 2), ("2. Controls", 3)]


def _raw_pdf(pages: list[list[str]]) -> bytes:
    """Build a minimal valid PDF with one text line per entry, top to bottom."""
    objects: list[bytes] = []
    n_pages = len(pages)
    page_ids = [4 + 2 * i for i in range(n_pages)]
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {n_pages} >>".encode())
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    for i, lines in enumerate(pages):
        ops = ["BT", "/F1 12 Tf", "72 720 Td", "14 TL"]
        for line in lines:
            ops.append(f"({line}) Tj T*")
        ops.append("ET")
        stream = "\n".join(ops).encode()
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {page_ids[i] + 1} 0 R >>".encode()
        )
        objects.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")

    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return bytes(out)


def make_pdf(path: Path, pages: list[list[str]] = PDF_PAGES, outline=PDF_OUTLINE) -> Path:
    """Write a small PDF with bookmarks. Outline pages are 1-based."""
    raw = path.with_suffix(".raw.pdf")
    raw.write_bytes(_raw_pdf(pages))
    writer = PdfWriter(clone_from=PdfReader(raw))
    for title, page in outline:
        writer.add_outline_item(title=title, page_number=page - 1)
    writer.add_metadata({"/Title": "Sample Standard"})
    with path.open("wb") as fh:
        writer.write(fh)
    raw.unlink()
    return path


@pytest.fixture
def corpus(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A copy of the fixture corpus plus a generated PDF, with cwd set to tmp_path."""
    root = tmp_path / "raw"
    shutil.copytree(FIXTURES / "corpus", root)
    make_pdf(root / "standard.pdf")
    monkeypatch.chdir(tmp_path)
    return root


class FakeEmbedder:
    """Deterministic stand-in for the real model: hashed bag of words, one token per word.

    Keeps tests fast and offline. The real model is covered by tests marked slow.
    """

    model_name = "fake-embedder"
    dimension = 64
    max_seq_length = 512

    def count_tokens(self, text: str) -> int:
        return len(text.split()) + 2  # +2 mirrors [CLS] and [SEP]

    def _vector(self, text: str) -> list[float]:
        import hashlib
        import math

        vec = [0.0] * self.dimension
        for word in text.lower().split():
            digest = hashlib.md5(word.strip(".,:;!?()`*").encode()).digest()
            vec[digest[0] % self.dimension] += 1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text)


@pytest.fixture
def fake_embedder() -> FakeEmbedder:
    return FakeEmbedder()
