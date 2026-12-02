# Release History — Cortensor Evidence Brief Agent

## v0.1.0 (2026-12-02)

Initial Cortensor Hackathon #5 release targeting `openminion==0.1.24`.

### Added
- Four `@tool(min_scope="READ_ONLY", idempotent=True)` primary-source research tools (`fetch_github_milestone`, `fetch_ibge_sidra_ipca15`, `fetch_rhine_hydrograph`, `compute_yoy_threshold`) plus inspectable CSV export.
- End-to-end `APIRuntime` + `Agent(output_type=EvidenceBrief)` + bounded `subagent("fact-reviewer")` workflow with durable `session_id` recall verification.
- Flight-recorder execution telemetry (`run-trace.json`, `report.md`) and standalone GitHub Pages dashboard (`docs/index.html`) with embedded 1080p HD demo (`docs/demo.mp4`).
- Provider example templates for Cortensor (`examples/agents.cortensor.json`), Ollama (`examples/agents.ollama.json`), OpenAI-compatible endpoints (`examples/agents.openai.json`), and offline CI (`examples/agents.echo.json`).
- Automated `pytest` verification suite (7 tests).
- Empirical Windows 11 + Python 3.14.4 SDK evaluation (`BUILDING_BLOCKS_TESTED.md`, `WHAT_WE_LEARNED.md`) and upstream bug report [`openminion/openminion#940`](https://github.com/openminion/openminion/issues/940).
