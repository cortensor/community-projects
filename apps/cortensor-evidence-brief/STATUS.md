# Project Status — Cortensor Evidence Brief Agent

- **Version**: `0.1.0`
- **Status**: `Active / Hackathon #5 Ready`
- **Pinned SDK**: `openminion==0.1.24`
- **License**: MIT
- **Maintainer**: `natashanore67-afk`

## Verified Capabilities

- 4 live, read-only, idempotent OpenMinion `@tool(min_scope="READ_ONLY", idempotent=True)` functions:
  - `fetch_github_milestone` (GitHub REST API)
  - `fetch_ibge_sidra_ipca15` (Brazil IBGE SIDRA Table 7062 REST API)
  - `fetch_rhine_hydrograph` (Germany WSV PEGELONLINE REST API v2 — 6 gauges)
  - `compute_yoy_threshold` (Deterministic base-effect & rounding-floor calculator)
- Strict Pydantic v2 `EvidenceBrief` structured outputs (`Agent(output_type=EvidenceBrief)`)
- Bounded reviewer `subagent(...)` delegation sharing the same `APIRuntime`
- Durable SQLite `session_id` isolation & multi-turn session recall verification
- Inspectable JSON, CSV, `run-trace.json`, and Markdown `report.md` artifact exports
- Static Flight-Recorder Web Dashboard (`docs/index.html`) + 1080p HD walkthrough (`docs/demo.mp4`)
- 7/7 automated `pytest` checks passing (`tests/test_workflow.py`)
- Upstream Windows CLI bug filed: [`openminion/openminion#940`](https://github.com/openminion/openminion/issues/940)

## Known Issues & Roadmap

- Windows legacy code pages (`cp936`/`cp1252`) crash `openminion run` on non-ASCII outputs (`openminion/openminion#940`); `evidence_brief_agent.cli` includes a defensive `sys.stdout.reconfigure(encoding="utf-8", errors="replace")` workaround.
- `Agent(output_type=EvidenceBrief)` does not inject the Pydantic JSON schema into the system prompt on `0.1.24` (`openminion/openminion#853`); mitigated explicitly via `_brief_schema_instruction()`.
- Planned: optional Cortensor Portal / Gemma4 live latency benchmark harness once Portal capacity is provisioned.
