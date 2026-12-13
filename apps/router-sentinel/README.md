# Router Sentinel (`router-sentinel`)

**Local-first OpenMinion `0.1.26` multi-tool agent for auditing Cortensor Routers, Streamable HTTP Remote MCP servers, and x402 API gateways — built for Cortensor Hackathon #5.**

[![OpenMinion 0.1.26](https://img.shields.io/badge/openminion-0.1.26-38bdf8.svg)](https://pypi.org/project/openminion/)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-22c55e.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-a855f7.svg)](LICENSE)
[![Tests: 11/11 PASS](https://img.shields.io/badge/pytest-11%2F11%20passing-10b981.svg)](tests/)

---

## Why This Matters for Cortensor Builders

Every Cortensor builder and AI agent operator wires external endpoints into autonomous workflows — Cortensor inference routers, Streamable HTTP MCP tool servers, and HTTP 402 (`x402`) API gateways. Before handing live traffic to an agent, operators need a reproducible, policy-gated verifier that:

1. **Probes live infrastructure with zero side effects (`min_scope="READ_ONLY"`):** Checks HTTP/TLS reachability, HTTP 402 payment contracts, Remote MCP JSON-RPC 2.0 (`initialize` + `tools/list`) tool inventories, and Cortensor Router `/info` / `/status` / `/models` readiness.
2. **Enforces OpenMinion ActionPolicy guardrails (`approval_callback`):** Auto-runs `READ_ONLY` probes, requests operator approval for `WRITE_SAFE` Markdown incident briefs, and **strictly blocks** `dangerous=True` endpoint quarantine actions unless explicitly authorized.
3. **Exercises all 10 OpenMinion `0.1.26` building blocks** — `Agent`, `Providers` (`cortensor`, zero-key `pollinations`, `openai`, `openrouter`, `ollama`, `echo`), `@tool`, `ActionPolicy`, durable SQLite `Sessions` (`resume=True`), `MemoryBundle` + SQLite v10 migrations, bundled `SKILL.md`, `Handoff` + bounded `subagent`, `task_update` telemetry, and `APIRuntime` diagnostics (`doctor`).
4. **Delivers actionable, test-reproducible SDK feedback** in [`BUILDING_BLOCKS_TESTED.md`](BUILDING_BLOCKS_TESTED.md), [`WHAT_WE_LEARNED.md`](WHAT_WE_LEARNED.md), [`tests/test_sdk_findings.py`](tests/test_sdk_findings.py), and [`patches/0001-validate-tool-min-scope.patch`](patches/0001-validate-tool-min-scope.patch).

---

## Demo Video & Live Visuals

- **HD Demo Video (68s, 1280×720 H.264 MP4):** [`docs/router_sentinel_demo.mp4`](docs/router_sentinel_demo.mp4)
- **Verified Live Model-Backed Evidence:** [`examples/live_run_evidence/latest_audit_brief.md`](examples/live_run_evidence/latest_audit_brief.md) · [`examples/live_run_evidence/latest_run_trace.json`](examples/live_run_evidence/latest_run_trace.json)

| Live Real-Model OpenMinion `0.1.26` Run | `11/11 pytest` + ActionPolicy & Handoff |
| --- | --- |
| ![Live Audit Run](docs/screenshots/02_live_model_run.png) | ![Pytest & Guardrails](docs/screenshots/03_pytest_guardrails.png) |

---

## Verified Live Real-Model Run (Zero-Key Out-of-the-Box)

Captured verbatim from `router-sentinel audit --provider pollinations --no-followup` using real OpenMinion `0.1.26` `Agent.run()` + real LLM tool calls (`Run ID: b2478e6658d9497e9347120be2de7adf`):

```text
Provider / Model      | pollinations / openai
Durable Session ID    | 54b5bdd9194b4abaa9be20c9db5395ff
Turn 1 Run ID / State | b2478e6658d9497e9347120be2de7adf (completed)
Turn 1 Stats          | {"input_tokens": 10535, "output_tokens": 669, "llm_calls": 5, "tool_calls": 2, "tool_errors": 0}
SQLite Storage Bytes  | 368640

Agent Output:
- HTTP `/health`: status 200, latency 509 ms.
- MCP `/mcp`: status HEALTHY, latency 556 ms, 84 tools.
```

---

## Quick Start (Python 3.11+)

```bash
python -m venv .venv
# Windows: .\.venv\Scripts\activate  |  macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"

# 1. Inspect OpenMinion 0.1.26 runtime posture, capabilities & tool inventory
router-sentinel doctor --provider echo

# 2. Run the full 11-test verification suite (unit + SDK integration + SDK findings)
pytest -v

# 3. Run a real model-backed audit with ZERO API keys (built-in free-tier pacing proxy)
router-sentinel audit \
  --http https://b2b-x402-gateway.lushha21.workers.dev/health \
  --mcp https://b2b-x402-gateway.lushha21.workers.dev/mcp \
  --provider pollinations \
  --no-followup

# 4. Run against a Cortensor Router / Portal node (full 5-tool + Handoff + 2-turn resume)
export CORTENSOR_BASE_URL="http://127.0.0.1:5010/api/v2/completions"
export CORTENSOR_API_KEY="your-cortensor-key"
router-sentinel audit \
  --http https://b2b-x402-gateway.lushha21.workers.dev/health \
  --mcp https://b2b-x402-gateway.lushha21.workers.dev/mcp \
  --router http://127.0.0.1:5010/api/v1 \
  --provider cortensor
```

---

## Key Documentation & Hackathon #5 Checklist

- **[`docs/SDK_WORKFLOW.md`](docs/SDK_WORKFLOW.md)** — Exact OpenMinion `0.1.26` runtime call graph & provider switching.
- **[`BUILDING_BLOCKS_TESTED.md`](BUILDING_BLOCKS_TESTED.md)** — Complete 10-block test matrix + empirical wire telemetry (`11,155` chars for 1 tool vs `20,927` chars for 5 tools due to per-tool `TaskCondition` schema duplication).
- **[`WHAT_WE_LEARNED.md`](WHAT_WE_LEARNED.md)** — 5 concrete product & architecture recommendations for OpenMinion + Cortensor miners.
- **[`patches/0001-validate-tool-min-scope.patch`](patches/0001-validate-tool-min-scope.patch)** — Proposed fail-fast validation patch for `@tool(min_scope=...)`.
- **[`skills/cortensor-endpoint-audit/SKILL.md`](skills/cortensor-endpoint-audit/SKILL.md)** — Reusable OpenMinion skill descriptor for Cortensor builders.
- **[`STATUS.md`](STATUS.md)** · **[`RELEASE.md`](RELEASE.md)** · **[`PROJECTS.yml`](PROJECTS.yml)** · **[`LICENSE`](LICENSE)** (MIT).

## External Dependencies Disclosure
- `openminion==0.1.26` (Apache-2.0), `httpx` (BSD-3-Clause), `pydantic` (MIT), `rich` (MIT), `pytest` (MIT).
- Default zero-key demo mode uses the public OpenAI-compatible `https://text.pollinations.ai/openai` endpoint; switchable via `--provider cortensor|openai|openrouter|ollama|echo`. No secrets or private keys are included anywhere in this repository.
