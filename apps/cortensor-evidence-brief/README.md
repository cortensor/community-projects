# Cortensor Evidence Brief Agent (`cortensor-evidence-brief`)

> **Cortensor Hackathon #5 Submission** · Built on **OpenMinion `0.1.24` Python SDK** · MIT License
> **Live Flight-Recorder Dashboard**: https://natashanore67-afk.github.io/cortensor-evidence-brief/
> **HD Demo Video (1080p MP4)**: https://natashanore67-afk.github.io/cortensor-evidence-brief/demo.mp4
> **Upstream SDK Bug Filed**: [`openminion/openminion#940`](https://github.com/openminion/openminion/issues/940)

---

## Overview

**Cortensor Evidence Brief Agent** (`cortensor-evidence-brief`) is a local-first, inspectable primary-source quantitative verification agent built directly on the **OpenMinion `0.1.24` Python SDK**.

Rather than summarizing secondary headlines, the agent executes read-only, idempotent OpenMinion `@tool` fetchers against machine-readable official endpoints (Germany's WSV PEGELONLINE hydrology REST API, GitHub REST API, Brazil's IBGE SIDRA statistical API, and exact base-effect threshold math), validates a strict Pydantic v2 `EvidenceBrief` structured output, delegates factual auditing to a bounded reviewer `subagent(...)` on the same shared `APIRuntime`, verifies durable SQLite `session_id` recall, and exports inspectable JSON, CSV, `run-trace.json`, and Markdown `report.md` flight-recorder artifacts.

## Architecture & OpenMinion `0.1.24` Workflow

```text
  Live Primary APIs (WSV PEGELONLINE · GitHub REST · IBGE SIDRA · Exact Base-Effect Math)
                                        │
                      @tool(min_scope="READ_ONLY", idempotent=True)
                                        ▼
         ┌─────────────────────────────────────────────────────────────┐
         │              Shared OpenMinion APIRuntime (SQLite)          │
         │                                                             │
         │  1. Primary Agent ("evidence-brief-miner")                  │
         │     output_type=EvidenceBrief · durable session_id          │
         │                        │                                    │
         │                        ▼                                    │
         │  2. Reviewer Subagent ("fact-reviewer")                     │
         │     subagent(miner, timeout_seconds=180) -> AUDIT VERDICT   │
         │                        │                                    │
         │                        ▼                                    │
         │  3. Session Recall Check (resumed session_id verification)  │
         └─────────────────────────────────────────────────────────────┘
                                        │
                                        ▼
     examples/live-run/{run-trace.json, report.md, *.json, *.csv} ──► docs/index.html
```

## Built-in Read-Only OpenMinion `@tool` Suite

| Tool | Scope | Live Machine-Readable Endpoint / Computation |
| :--- | :---: | :--- |
| `fetch_rhine_hydrograph` | `READ_ONLY` | Germany WSV PEGELONLINE REST API v2 across 6 upstream-to-target gauges (`MAXAU`, `SPEYER`, `WORMS`, `RAUNHEIM_MAIN`, `MAINZ`, `KAUB`) with 24h/48h recession deltas |
| `fetch_github_milestone` | `READ_ONLY` | GitHub REST API milestone completion rate, release-blocker labels, and backport counts (`golang/go` Milestone #457 `Go1.27.5`) |
| `fetch_ibge_sidra_ipca15` | `READ_ONLY` | Brazil IBGE SIDRA Table 7062 official monthly, YTD, and 12-month IPCA-15 inflation series |
| `compute_yoy_threshold` | `READ_ONLY` | Deterministic YoY base-effect & 1-decimal rounding-floor threshold proof with CSV export |

## Quickstart & Reproducible Run

```powershell
# 1. Create virtualenv and install pinned OpenMinion 0.1.24 + package
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\pip.exe install -e .

# 2. Initialize OpenMinion local config & run diagnostics
.\.venv\Scripts\openminion.exe config init --provider echo
.\.venv\Scripts\openminion.exe doctor

# 3. Run automated verification suite (7/7 passing: exports, @tool metadata, math, Pydantic, subagent, session isolation)
.\.venv\Scripts\pytest.exe -v

# 4. Run all 4 live primary-source tools & persist inspectable JSON/CSV snapshots
.\.venv\Scripts\python.exe -m evidence_brief_agent.cli all --tools-only --out examples/live-run

# 5a. Run full real model-backed workflow via Cortensor Router
$env:CORTENSOR_API_KEY = "your-key"
.\.venv\Scripts\python.exe -m evidence_brief_agent.cli rhine-kaub --config examples/agents.cortensor.json --review --verify-recall --out examples/live-run

# 5b. Or run with any local OpenAI-compatible model (e.g. llama-server / Qwen2.5-1.5B-Instruct on 127.0.0.1:8088/v1)
.\.venv\Scripts\python.exe -m evidence_brief_agent.cli rhine-kaub --config examples/agents.local-openai.json --review --verify-recall --out examples/live-run
```

## Documentation & Hackathon Artifacts

- **Building Blocks Tested (`8/8`)**: [`BUILDING_BLOCKS_TESTED.md`](BUILDING_BLOCKS_TESTED.md)
- **Actionable SDK Feedback & Findings**: [`WHAT_WE_LEARNED.md`](WHAT_WE_LEARNED.md) (and [`FINDINGS.md`](FINDINGS.md))
- **Upstream Bug Report**: [`openminion/openminion#940`](https://github.com/openminion/openminion/issues/940) (`UnicodeEncodeError` crash on Windows `cp936`/`cp1252` consoles in `openminion run`)
- **Live Executed Trace & Artifacts**: [`examples/live-run/run-trace.json`](examples/live-run/run-trace.json) · [`examples/live-run/report.md`](examples/live-run/report.md)
- **Project Status & Releases**: [`STATUS.md`](STATUS.md) · [`RELEASE.md`](RELEASE.md)
