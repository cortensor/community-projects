# Project Status – TriageMinion

**Maintainer:** @simsue-labs
**Current Version:** v0.1.1
**Status:** Active (Cortensor Hackathon #5 entry, submitted 2026-12-05)

## Current State

- Working end-to-end: GitHub REST read → one structured verdict per issue → `report.md`,
  `verdicts.jsonl`, a cost manifest, and an idempotent `state.json`.
- Real model-backed runs committed under `runs/` (issues #990, #979, #976, #973 of
  `openminion/openminion`, free-tier Groq models).
- Eleven offline tests; no network, no API key.
- Upstream report and fix PR filed: openminion/openminion#999 and #1000.

## Next Steps

- Portal-backed run once hosted access is coordinated (tool calling is not exposed on the
  compatibility route today, which is why the demo uses Groq).
- `--context-budget` so one turn fits a small tokens-per-minute tier without manual trimming.
- Schedule the triage and post a weekly digest as a comment on a tracking issue.

## Known Issues

- `Agent.run().text` carries a `"<default agent name>: "` prefix (openminion#567); the structured
  extractor tolerates it, but it is the first thing that breaks `output_type` validation.
- On an 8k TPM free tier a nine-tool-call run is rate-limited and takes 4–6 minutes; the retry
  layer recovers, but a 413 first reads like a hard failure.
- A session id containing `/` silently drops memory context (fixed in openminion#1000).
