# Release — Research Brief Agent v0.1.0

First public release for Cortensor Hackathon #5 (19 Dec 2026).

- Two-stage OpenMinion agent: tool-based research (`brief_search`,
  `brief_fetch`, `forced_tools`, run-scoped source registry) → typed
  synthesis (`output_type=ResearchBrief`) → deterministic local citation
  verification (SUPPORTED / PARTIAL / WEAK_OVERLAP / SOURCE_NOT_FETCHED).
- Permission-scoped tools (`min_scope="READ_ONLY"`, `idempotent=True`),
  explicit session IDs per stage, visible error surfaces
  (`ProviderError`, `TurnTimeoutError`, `AgentOutputValidationError` with
  preserved raw text).
- Key-free repository: provider key via `GEMINI_API_KEY` env var.
- Evidence: first run + three preserved failed attempts + 16 Dec 2026 demo
  run (5/5 SUPPORTED) in the source repo's `evidence/`.
- Demo video (2:53): https://vimeo.com/1255687050
- License: MIT.
