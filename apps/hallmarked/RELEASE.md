# Release notes

## v0.1.0 (2026-12-11)

First release, for Cortensor Hackathon #5. Pinned to `openminion==0.1.25`.

- `check` and `verify`: mechanical finding checks, signed hash-chained evidence bundles, offline
  verification that re-runs every check.
- `review`: reviewer workers on a pinned snapshot across several providers, two judges on different
  providers, a second-opinion model, a human gate for disputed findings and a merged final review.
- `triage`: labels, duplicates, file references and a reply draft for a GitHub issue; nothing is posted.
- `canary`: worker, clean and judge known-answer jobs, with a printed schedule line.
- `probe`: one probe per OpenMinion building block and provider, written as a signed probe bundle.
- `report` and `notes`: reputation table and the two hackathon notes, from verified bundles only.
- `post`: approval-gated posting of an accepted review after a typed `yes`.
- `mcp serve`: Hallmarked's tools published over MCP through OpenMinion's entry-point registrar.
- Evidence: `evidence/probe-offline` (echo) and `evidence/probe-live` (Gemini and OpenRouter free tiers).
