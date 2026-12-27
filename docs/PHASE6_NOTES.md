# Notes for Phase 6 (build the 50-question evaluation set)

- eval/seed_questions.txt "PDF p." means the physical page in the PDF viewer, 1-based. pypdf counts pages from 0, so "PDF p.25" is index 24.
- Two-part seed questions (optional email/default value; CORS origin plus the "*" with credentials reason; JWT library plus password storage; Kubernetes workers plus why; pinning plus SSDF practice): score "both parts correct" separately from "one part correct".
- Add questions about numbers or tables in the PDFs.
- Add questions with ambiguous wording.
- The seed file is the trusted core of the set. Do not edit or drop seed questions without asking the owner.

- Q7 (six CSF Functions): p.8 is the primary source (the list). p.10 only names the six Functions in a prose paragraph, so a retrieval that finds only p.10 scores as "partial", not a full hit.
