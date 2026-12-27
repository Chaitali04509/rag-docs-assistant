# Decisions

## D-001: Document corpus (2026-12-26)

**Decision:** Use the FastAPI documentation (Markdown) plus public NIST standards (PDF) as the corpus for the RAG assistant.

**Why:** The sources are public and legally reusable, the content is technical enough to ask real questions about, and mixing Markdown with PDFs exercises two different loaders. The framing is an onboarding assistant for a software team.

### Sources

| Source | URL | Licence | Version retrieved | Retrieved on | Files used |
| --- | --- | --- | --- | --- | --- |
| FastAPI docs (English) | https://github.com/fastapi/fastapi (docs/en/docs: tutorial, deployment) | MIT | commit a2041abbd9a840b67d3e0567852ac548303bbdde | 2026-12-26 | 60 Markdown files |
| NIST AI RMF 1.0 (AI 100-1) | https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.100-1.pdf | Cover states available free of charge; not redistributed in this repo | January 2023 | 2026-12-26 | 1 PDF (48 pages) |
| NIST AI RMF Generative AI Profile (AI 600-1) | https://doi.org/10.6028/NIST.AI.600-1 | Cover states available free of charge; not redistributed in this repo | July 2024 | 2026-12-26 | 1 PDF (64 pages) |
| NIST Cybersecurity Framework 2.0 (CSWP 29) | https://nvlpubs.nist.gov/nistpubs/CSWP/NIST.CSWP.29.pdf | Cover states available free of charge; not redistributed in this repo | February 26, 2024 | 2026-12-26 | 1 PDF (32 pages) |
| NIST SSDF (SP 800-218) | https://doi.org/10.6028/NIST.SP.800-218 | Cover states available free of charge; not redistributed in this repo | Version 1.1 (February 2022) | 2026-12-26 | 1 PDF (36 pages) |

### Git policy
Raw files live in data/raw/ and are git-ignored. The repo commits only a corpus manifest and a download script, so anyone can rebuild the same corpus.

### Known limits
- English-only, and tied to one snapshot of the FastAPI docs.
- Some FastAPI pages contain include markers that point to code files not downloaded. They are stripped during cleaning.
- Evaluation scores apply only to this corpus and should not be generalized.
- NIST states AI RMF 1.0 is being revised, so the version here is a snapshot.
