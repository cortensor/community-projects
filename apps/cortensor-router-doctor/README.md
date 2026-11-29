# Cortensor Router Doctor (`cortensor-router-doctor`)

> **Cortensor Hackathon #5 Submission** — An OpenMinion `0.1.24` Python SDK diagnostic, config-audit, and incident-triage agent built for Cortensor Router / Portal & local-LLM operators.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![OpenMinion](https://img.shields.io/badge/openminion-0.1.24-green.svg)](https://github.com/OpenMinion/openminion)
[![Python](https://img.shields.io/badge/python-3.11+-blue.svg)](requirements.txt)

## What It Does

`cortensor-router-doctor` gives Cortensor & OpenMinion builders a repeatable, safety-gated CLI workflow to diagnose broken node/router configurations and incidents before wasting compute or leaking credentials:

1. **Audits `agents.json` for Cortensor & OpenMinion pitfalls (`audit_openminion_config`):** catches inline API keys (`INLINE_PROVIDER_SECRET`), invalid `/api/v2/completions` paths, `timeout_seconds < precommit_timeout_seconds + transport_timeout_buffer_seconds`, low `result_wait_attempts`, empty `dedicated_session_ids`/`ephemeral_session_ids`, unsupported `agents.<id>.permission_mode`, and short `gateway.api_turn_timeout_seconds`.
2. **Analyzes Cortensor Router logs (`parse_router_logs`):** classifies `precommit_timeout`, `session_pool_exhausted`, `5xx`, `401/403`, `429`, and policy denials with p50/p95 latency percentiles.
3. **Probes live inference endpoints (`probe_inference_endpoint`):** checks local Ollama, Cortensor Portal (`/v1/models`), or Cortensor Router (`/api/v2/status`) reachability, HTTP status, latency, and detected models.
4. **Produces Pydantic-validated `IncidentReport` JSON (`subagent` + `output_type`):** delegates verified telemetry to a bounded OpenMinion subagent that returns a strictly typed JSON report.
5. **Writes Markdown remediation runbooks behind OpenMinion's `approval_callback` gate (`write_remediation_runbook`):** enforces workspace path confinement AND explicit operator approval (`deny` vs single-use `allow_once`).
6. **Streams typed turn telemetry (`APIRuntime.submit_turn` + `handle.stream()`):** exercises OpenMinion's low-level runtime streaming API with explicit `ProviderError` / `TurnTimeoutError` handling.

## Demo Video

- **YouTube Unlisted HD Terminal Demo (1m34s, 1280×720, captured from real `openminion==0.1.24` + Ollama `qwen2.5:3b` runs):** https://youtu.be/8FOSaLU08h0

## OpenMinion `0.1.24` SDK Architecture

```text
CLI (cortensor_router_doctor.cli)
 ├── audit      ─▶ Agent(tools=[collect_node_snapshot, ...], forced_tools=...)
 │                  └─▶ subagent(output_type=IncidentReport) ─▶ validated JSON
 ├── followup   ─▶ Agent(session_id="cortensor-audit-v3") vs isolated session
 ├── remediate  ─▶ Agent(tools=[write_remediation_runbook]) / Handoff(target=writer)
 │                  └─▶ approval_callback (deny vs single-use allow_once) ─▶ runbook.md
 └── stream     ─▶ APIRuntime.submit_turn() ─▶ handle.stream() (TurnChunk events)
```

Read the full technical evaluation and 5 reproducible `openminion==0.1.24` findings:
- [`BUILDING-BLOCKS.md`](BUILDING-BLOCKS.md) — Matrix of all 9 OpenMinion building blocks tested
- [`WHAT-WE-LEARNED.md`](WHAT-WE-LEARNED.md) — Top 5 actionable recommendations for OpenMinion & Cortensor
- [`FINDINGS.md`](FINDINGS.md) — Exact repro steps, expected vs. actual behavior, and sanitized logs

## Quick Start (100% Local, Zero API Keys Required)

### 1. Install dependencies & pull a local Ollama model
```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS / Linux:      source .venv/bin/activate
pip install -r requirements.txt
ollama pull qwen2.5:3b
```

### 2. Initialize an isolated OpenMinion Ollama config
```bash
export OPENMINION_HOME="$PWD"
export OPENMINION_DATA_ROOT="$PWD/.openminion"
openminion setup --provider ollama --model qwen2.5:3b --no-chat
```
> **Important (`FINDINGS.md` #1):** Set `"tool_call_strategy": "native"` under `providers.ollama` in `.openminion/agents.json` so `forced_tools` and `approval_callback` execute natively on tool-capable Ollama models.

*(Provider-neutral: to run against Cortensor Portal or Router instead, run `openminion setup --provider cortensor-portal --model oss-20b --no-chat` or `--provider cortensor-router` with `CORTENSOR_API_KEY` set—zero code changes required.)*

### 3. Run the diagnostic workflows
```bash
# 1. Live tool-backed audit + Pydantic-validated IncidentReport
python -m cortensor_router_doctor.cli audit --save-json runs/incident-report.json

# 2. Write-tool approval gate: DENY (blocks write cleanly -> runbook_exists=False)
python -m cortensor_router_doctor.cli remediate --mode write --approval deny --output runs/denied-runbook.md

# 3. Write-tool approval gate: ALLOW ONCE (writes runbook -> runbook_exists=True, denies 2nd call)
python -m cortensor_router_doctor.cli remediate --mode write --approval allow_once --output runs/remediation-runbook.md

# 4. Typed chunk streaming via APIRuntime.submit_turn()
python -m cortensor_router_doctor.cli stream

# 5. Run deterministic unit tests (6/6 passing)
pytest tests/test_doctor.py -v
```

## Real Captured Outputs (Zero Mocks)

- `examples/run1_audit/audit.log` & `examples/run1_audit/incident-report.json` — Live Ollama `qwen2.5:3b` audit + validated Pydantic JSON (`overall_status: "critical"`, 5 structured findings, `confidence: 0.92`, 39.84s).
- `examples/run2_session/followup.log` — Captured reproduction of Finding #3 (`act_loop_adaptive` error leak when `tools=None` under native Ollama).
- `examples/run3_approval/write-deny.log`, `write-allow.log`, & `remediation-runbook.md` — Live proof of OpenMinion's `approval_callback` blocking denied writes, permitting a single write to disk, and blocking a duplicate retry.
- `examples/run4_stream/stream.log` — Live `APIRuntime.submit_turn()` streaming 12 typed `TurnChunk` events (`status: 11`, `final_text: 1`).

## Dependencies & License

- External dependencies: `openminion>=0.1.24`, `httpx`, `pydantic`, `pytest` (listed in `requirements.txt`).
- Sample configs (`samples/broken-cortensor-agents.json`) contain **placeholder dummy strings only** — no real API keys or private data.
- Licensed under the [MIT License](LICENSE).
