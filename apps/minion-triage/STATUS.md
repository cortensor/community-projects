# MinionTriage — Project Status

- **Status:** Active (Cortensor Hackathon #5 submission — v0.1.0)
- **OpenMinion SDK Verified:** `openminion==0.1.24` (pinned)
- **Provider Validation:** Validated live on Gemini via OpenMinion 0.1.24 (`examples/live-run-output.md`, `examples/live-run-telemetry.json`); Cortensor Portal profile configured but untested pending access (not penalized per Hackathon #5 rules).
- **Test Suite:** 19 passing (`python -m pytest -v` covering 11 ingestion/workspace-confinement unit tests, 4 full OpenMinion 0.1.24 E2E workflows, and 4 upstream SDK findings)

## Current Capabilities
- Ingests live GitHub issue URLs (via GitHub REST API) or local bug report JSON fixtures.
- Verifies referenced files & symbols against a target repository using workspace-confined `READ_ONLY` OpenMinion `@tool`s.
- Produces structured Pydantic v2 `TriageClassification` and bounded `subagent()` `ReproPlan` (supporting both `pytest` and `vitest` stubs).
- Enforces OpenMinion `ActionPolicy` approval gating (`allow_once` vs `deny`) on peer `Handoff` + `WRITE_SAFE` disk writes.
- Streams typed `TurnChunk` events via `APIRuntime.submit_turn()` and emits structured Markdown + JSON telemetry.
- Provider-neutral configuration supporting Cortensor Portal (`oss-20b`), Cortensor Router (`gpt-oss-20b`), Gemini, OpenRouter, OpenAI, Ollama, and offline `local-replay`.

## Roadmap
- Submit confirmed upstream bug reports & fix PRs from `UPSTREAM-SDK-FINDINGS.md` to `OpenMinion/openminion`.
- Add optional GitHub PR comment posting behind an explicit `WRITE_SAFE` approval gate.
- Add Cortensor Portal live latency & tool-calling reliability benchmarks once Portal access window opens.
