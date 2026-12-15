# Project Status – Spam Sentry

**Maintainer:** @zero-bots
**Current Version:** v0.1.0
**Status:** Active (Cortensor Hackathon #5 entry)

## Current State
- Works end to end on a local model (Ollama `qwen2.5:3b`, laptop CPU, no API key) and on live GitHub repos.
- 10 tests pass (`pytest -q`), including the real `openminion.Agent` with the `echo` provider.
- Suggestions only: it never labels, closes or comments.

## Next Steps
- Run the same `agents.json` against the `cortensor` provider (Portal) once access is granted, and compare with the local 3B model.
- Optional GitHub Action that posts the report as a workflow artifact (still read-only).

## Known Issues
- On `qwen2.5:3b`, 9 of 20 single turns were usable (see BUILDING_BLOCKS_TESTED.md); the retry loop and the table fallback cover this.
- Signals are heuristics: a high score means "a human should look", never "this person is a bot". Active, legitimate contributors who open many items at once get a small burst score.
