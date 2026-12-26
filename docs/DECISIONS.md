# Decisions

## D-001: Document corpus (2026-12-26)

**Decision:** Use the FastAPI documentation (Markdown) plus public NIST standards (PDF) as the corpus for the RAG assistant.

**Why:** The sources are public and legally reusable, the content is technical enough to ask real questions about, and mixing Markdown with PDFs exercises two different loaders. The framing is an onboarding assistant for a software team.

### Sources

| Source | URL | Licence | Version retrieved | Retrieved on | Files used |
| --- | --- | --- | --- | --- | --- |
| FastAPI docs (English) | https://github.com/fastapi/fastapi (docs/en/docs: tutorial, deployment) | MIT | commit a2041abbd9a840b67d3e0567852ac548303bbdde | 2026-12-26 | (fill in file count) |
| NIST AI RMF 1.0 (AI 100-1) | (fill in nist.gov URL) | (fill in usage note) | (fill in) | (fill in) | 1 PDF |
| NIST AI RMF Generative AI Profile (AI 600-1) | (fill in nist.gov URL) | (fill in usage note) | (fill in) | (fill in) | 1 PDF |
| NIST Cybersecurity Framework 2.0 | (fill in nist.gov URL) | (fill in usage note) | (fill in) | (fill in) | 1 PDF |
| NIST SSDF (SP 800-218) | (fill in nist.gov URL) | (fill in usage note) | (fill in) | (fill in) | 1 PDF |

### Git policy
Raw files live in data/raw/ and are git-ignored. The repo commits only a corpus manifest and a download script, so anyone can rebuild the same corpus.

### Known limits
- English-only, and tied to one snapshot of the FastAPI docs.
- Some FastAPI pages contain include markers that point to code files not downloaded. They are stripped during cleaning.
- Evaluation scores apply only to this corpus and should not be generalized.
