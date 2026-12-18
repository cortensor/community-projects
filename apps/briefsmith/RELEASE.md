# Release notes — BriefSmith

## v0.1.0 — 2026-12-18
- First public release for Cortensor Hackathon #5.
- Deterministic Wikipedia fact layer (`facts.json` evidence bundle) +
  OpenMinion `Agent` with two read-only tools (`lookup_wikipedia`,
  `fetch_page_text`).
- Provider-agnostic: OpenRouter free model, local Ollama, or echo smoke
  test, selected by `openminion setup` — zero code changes.
- Demo video (silent, captioned) in `docs/demo/`, example brief +
  facts in `examples/`.
