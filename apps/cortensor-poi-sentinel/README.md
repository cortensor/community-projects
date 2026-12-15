# Cortensor PoI Sentinel (`cortensor-poi-sentinel`)

**Proof-of-Inference (PoI) consensus verifier, Cortensor/OpenMinion config hygiene auditor, and readiness sentinel built on the OpenMinion `0.1.26` Python SDK.**

Built for **Cortensor Hackathon #5** (DoraHacks `#2418`, Cortensor Mainnet Full Alpha).

- **Demo Video (71.8s):** [Watch / Download `cortensor-poi-sentinel_emma.mp4`](https://github.com/XYZyrAI/cortensor-poi-sentinel/releases/download/v0.1.0/cortensor-poi-sentinel_emma.mp4)
- **Standalone Repository:** https://github.com/XYZyrAI/cortensor-poi-sentinel

## What It Does

1. **Workspace & Secret Hygiene Scanning (`inspect_workspace_config`)**:
   - Detects `OPENMINION_DISABLE_SECURITY_POLICY=true` policy bypasses, plaintext API keys in `.env`, inline `cortensor.api_key` values in `agents.json`, legacy `/api/v1/` Cortensor URLs, unpinned `openminion` dependencies, and the `api_mode="auto"` + `/chat/completions` routing pitfall in OpenMinion `0.1.26`.
   - Redacts API keys and Bearer tokens inline (`redact_secrets`) before any payload reaches a model or report file.
2. **Multi-Endpoint PoI Consensus Probing (`probe_poi_consensus`)**:
   - Sends deterministic probes across Cortensor `/api/v2/completions` and OpenAI-compatible `/v1/chat/completions` endpoints, validates JSON schema conformance, and computes `agreement_ratio`, `schema_pass_rate`, `median_latency_ms`, `p95_latency_ms`, and `drift_detected`.
3. **Evidence-Gated OpenMinion Agent + Read-Only Critic Subagent**:
   - Primary `Agent` (`output_type=PoIAuditVerdict`) executes read-only tools and emits a strict Pydantic verdict.
   - Bounded `subagent(...)` (`poi-critic`, `output_type=CriticReview`) independently calls `verify_evidence_claims` against `EvidenceLedger` to catch ungrounded or fabricated metric claims.
4. **Policy-Gated Report Persistence & Streamed Turn Lifecycle**:
   - `write_audit_report` (`@tool(min_scope="WRITE_SAFE", idempotent=False)`) requires explicit `approval_callback` or `handle.resolve_approval(..., decision="allow_once")` confirmation.
   - Supports `APIRuntime.submit_turn()` streaming (`openminion.turn-stream.v1`), `idempotency_key` deduplication, `session_id` isolation / `resume=True` continuity, and portable `MemoryBundle` export/import.

## Setup & Installation

Requires **Python 3.11+** (tested on Python 3.12.10 on Windows).

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

## Quick Start (Offline Mock Cortensor Router — Zero API Keys)

```powershell
# 1. Deterministic config & secret hygiene scan
.\.venv\Scripts\cortensor-poi-sentinel.exe scan examples\sample_cortensor_app --json

# 2. Full OpenMinion Agent + Critic Subagent + Gated Report audit (offline mock router)
.\.venv\Scripts\cortensor-poi-sentinel.exe audit examples\sample_cortensor_app --offline-mock --write-report --allow-write

# 3. Streamed APIRuntime.submit_turn() + openminion.turn-stream.v1 approval demo
.\.venv\Scripts\cortensor-poi-sentinel.exe stream-demo
```

## Live Real-Model Run (Ollama `qwen2.5:14b`) & Cortensor Usage

Verified live against local Ollama (`qwen2.5:14b`, `43.59s`, `critic.grounded: true`, approval-gated report written):

```powershell
.\.venv\Scripts\cortensor-poi-sentinel.exe audit examples\sample_cortensor_app `
  --provider ollama `
  --model qwen2.5:14b `
  --timeout 180 `
  --write-report `
  --allow-write `
  --report-dir docs\examples
```

- Recorded live JSON output: [`docs/examples/live-ollama-qwen2.5-14b-audit.json`](docs/examples/live-ollama-qwen2.5-14b-audit.json)
- Approval-gated Markdown report: [`docs/examples/live-ollama-qwen2.5-14b-report.md`](docs/examples/live-ollama-qwen2.5-14b-report.md)

For Cortensor Router / Portal (never commit `.env` or inline keys):

```powershell
$env:CORTENSOR_API_KEY = "your_cortensor_key"
.\.venv\Scripts\cortensor-poi-sentinel.exe audit examples\sample_cortensor_app `
  --provider cortensor `
  --base-url "http://127.0.0.1:8080/v1" `
  --api-mode openai_chat `
  --model "gpt-oss-20b"
```

## Running Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

> **Windows Sandbox Note:** OpenMinion's `gateway_call` creates an `asyncio` event loop per turn (which uses a loopback `socketpair` on Windows) and the offline integration tests bind an in-process HTTP mock router on `127.0.0.1:0`. Run tests in a normal Windows shell (or with loopback allowed).

## Documentation & Hackathon Deliverables

- [`docs/SDK_WORKFLOW.md`](docs/SDK_WORKFLOW.md) — Architecture and OpenMinion `0.1.26` SDK workflow
- [`PRODUCT_FEEDBACK.md`](PRODUCT_FEEDBACK.md) — Actionable SDK & Cortensor provider feedback with code-level repros
- [`BUILDING_BLOCKS_TESTED.md`](BUILDING_BLOCKS_TESTED.md) — Matrix of OpenMinion `0.1.26` building blocks exercised
- [`WHAT_WE_LEARNED.md`](WHAT_WE_LEARNED.md) — Key engineering lessons from Hackathon #5
- [`DEMO_SCRIPT.md`](DEMO_SCRIPT.md) — 3-minute narrated video demo script
- [`PR_INSTRUCTIONS.md`](PR_INSTRUCTIONS.md) — Step-by-step checklist for submitting the PR to `Cortensor/community-projects`
