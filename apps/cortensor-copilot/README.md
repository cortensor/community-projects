# Cortensor Node & Inference Readiness Copilot (`cortensor-copilot`)

**Built on OpenMinion `0.1.25` for Cortensor Hackathon #5**

`cortensor-copilot` is a local-first, multi-agent diagnostics and remediation assistant for Cortensor builders deploying agents on **Cortensor Router** (`/api/v2/completions`) and **Cortensor Portal** (`https://api.cortensor.app/v1`). It audits `agents.json` configurations, probes router/portal endpoints, parses router logs for off-chain URN / precommit / 45s timeout failures, recalls past incident mitigations from a portable memory bundle, synthesizes a prioritized remediation plan via a bounded `subagent`, and applies backup-protected config patches strictly behind an explicit `WRITE_SAFE` operator approval gate.

---

## OpenMinion `0.1.25` SDK Building Blocks Exercised

1. **Shared `APIRuntime`** (`APIRuntime.from_config_path`) + `runtime.runtime_posture()` inspection.
2. **Typed `@tool` suite with least-privilege scopes:**
   - `READ_ONLY` auto-approved: `inspect_cortensor_config`, `probe_cortensor_endpoint`, `analyze_router_logs`, `query_incident_memory`
   - `WRITE_SAFE` policy-gated: `apply_config_remediation` (backup-protected, refuses to write plaintext `api_key` secrets)
3. **Structured Pydantic v2 `output_type`:** `ReadinessAuditReport` and `RemediationPlan` with explicit `ProviderError`, `TurnTimeoutError`, and `AgentOutputValidationError` handling.
4. **Multi-agent delegation (`subagent` + `Handoff`):**
   - Isolated `subagent(parent, name="remediation-architect", output_type=RemediationPlan)`
   - Policy-gated `Handoff(target=patch_executor)` + `approval_callback` proving both `deny` and `allow_once`.
5. **Durable Session & Portable Incident Memory:** Stable `session_id` across multi-turn triage plus JSON incident bundle append/query.
6. **Reusable OpenMinion Skill:** [`skills/cortensor-readiness-triage/SKILL.md`](skills/cortensor-readiness-triage/SKILL.md).

---

## Quick Start (`$0` Setup, Python 3.11+)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install openminion pytest
```

### 1. Run the 1-Command Deterministic Demo (Zero API Keys Required)
Spins up a local loopback Cortensor Router simulator and OpenAI-compatible wire server to exercise the full real OpenMinion `0.1.25` runtime, 5 `@tool` calls, `subagent`, `Handoff` deny/allow approval flow, and post-patch verification (`3 -> 0` findings):

```bash
PYTHONPATH=. python -m cortensor_copilot demo
```

### 2. Run Against a Real Cloud Model (Zero Local LLM Required — `$0` Additional Spend)
Edit [`configs/agents.json`](configs/agents.json) (pre-configured for `9router-free` [`ocg/minimax-m3`], `cortensor-portal`, `gemini-free`, `groq-free`, `openrouter-free`, and `cortensor-router` — **zero local LLM weights required**).

**Transparent Scope & Live Cortensor Portal Limitation:**
- Per the official Hackathon #5 docs (`docs-v2.cortensor.network/ecosystem/hackathon-5`), Cortensor Portal access (`CORTENSOR_API_KEY`) is coordinated via Cortensor Discord and is **optional for qualification and core scoring** (*"Participants without access will not be penalized"*).
- **Live Cortensor Portal inference has NOT yet been executed** because a Discord-provisioned `CORTENSOR_API_KEY` is not yet held. Running `probe_cortensor_endpoint("https://api.cortensor.app/v1")` verified **endpoint reachability and auth posture ONLY** (`HTTP 401`, `missing_api_key`, `1131 ms` against `https://api.cortensor.app/v1/models`) — **this is NOT a live inference test**.
- **Verified Live Real-Model Execution (`live-9router-run-evidence.json`):** Executed all 3 OpenMinion `0.1.25` stages (`Coordinator` + `run_full_readiness_diagnostics`, isolated `subagent`, and direct `WRITE_SAFE` `approval_callback` gate — `post_deny=3 -> allow_once -> post_allow=0` with `.json.bak` backup) end-to-end against real cloud model **`minimax-m3`** via an OpenAI-compatible gateway (`9Router` + `OpenAIGatewayCompatProxy`) across **20 `HTTP 200 OK` LLM hops in `163.07s`** with zero local LLM weights. Full `Handoff(target=patch_executor)` `deny + allow_once` delegation is additionally verified in `python -m cortensor_copilot demo` and `tests/test_copilot.py`.

```bash
# Copy the broken sample config to a temp working path (fixtures/ is protected from in-place mutation):
cp fixtures/sample-broken-cortensor.json /tmp/target-agents.json

# Cortensor Portal (once CORTENSOR_API_KEY is obtained via Cortensor Discord):
export CORTENSOR_API_KEY="..."
PYTHONPATH=. python -m cortensor_copilot audit --agent cortensor-portal --low-roundtrip --target-config /tmp/target-agents.json

# OpenAI-Compatible Multi-Provider Gateway (9Router, $0 additional spend, zero local LLM):
export NINEROUTER_API_KEY="..."
PYTHONPATH=. python -m cortensor_copilot audit --agent 9router-free --low-roundtrip --target-config /tmp/target-agents.json

# Free-tier Cloud OpenAI-Compatible Endpoints ($0, zero local LLM):
export GEMINI_API_KEY="..."
PYTHONPATH=. python -m cortensor_copilot audit --agent gemini-free --low-roundtrip --target-config /tmp/target-agents.json

# Or Groq / OpenRouter free tier:
export GROQ_API_KEY="..."
PYTHONPATH=. python -m cortensor_copilot audit --agent groq-free --low-roundtrip --target-config /tmp/target-agents.json

# Or direct Cortensor Router:
PYTHONPATH=. python -m cortensor_copilot audit --agent cortensor-router --router-url http://127.0.0.1:8080/api/v2/completions --target-config /tmp/target-agents.json
```

### 3. Run Automated Tests, Upstream Bug Reproductions & Patch Verification
```bash
# Run all 13 local E2E, safety, compat-proxy & OpenMinion 0.1.25 bug-repro tests:
PYTHONPATH=. pytest -v tests/test_copilot.py tests/test_upstream_bug_repros.py

# Verify both surgical upstream fix patches apply cleanly to OpenMinion 0.1.25 (commit a9a798c):
git -C /path/to/openminion apply --check /path/to/patches/01-cortensor-provider-reliability.patch
git -C /path/to/openminion apply --check /path/to/patches/02-sdk-tool-handoff-robustness.patch
```

**Live Cortensor Portal Reachability Check (Auth Posture Only — NOT Inference):** `probe_cortensor_endpoint("https://api.cortensor.app/v1")` returned `HTTP 401` (`missing_api_key`, `1131 ms`) from `https://api.cortensor.app/v1/models`, confirming live endpoint reachability and auth-gate detection without claiming Portal inference.

---

## Dependencies & License

- **License:** MIT ([`LICENSE`](LICENSE)).
- **External Dependencies:** `openminion>=0.1.25` (plus its transitive deps `pydantic>=2.0`, `httpx>=0.27`, `rich>=13.0`), and `pytest` for test execution. No local LLM runtimes or paid APIs required.

---

## Companion Hackathon #5 Deliverables

- **Live Demo Video (YouTube, 1080p, 2:44):** https://youtu.be/4zt9YGXzgrU *(local source: [`demo/cortensor-copilot-demo-1080p.mp4`](demo/cortensor-copilot-demo-1080p.mp4))*
- **Live Cloud-Model Telemetry Evidence (`minimax-m3`, 20 HTTP 200 hops):** [`live-9router-run-evidence.json`](live-9router-run-evidence.json)
- **Building Blocks Tested & 5+1 Verified OpenMinion `0.1.25` Findings:** [`BUILDING_BLOCKS_TESTED.md`](BUILDING_BLOCKS_TESTED.md)
- **What We Learned & Top 6 Actionable Product Improvements:** [`WHAT_WE_LEARNED.md`](WHAT_WE_LEARNED.md)
- **Upstream Fix PR Patches (verified against 187 upstream tests):** [`patches/`](patches/)

## Live Public Release & Upstream PR Links
- **Public Repository:** https://github.com/chrisdelon666/cortensor-copilot
- **OpenMinion Fork:** https://github.com/chrisdelon666/openminion
- **Upstream PR #1 (Cortensor provider reliability):** https://github.com/openminion/openminion/pull/1069
- **Upstream PR #2 (SDK tool handoff robustness):** https://github.com/openminion/openminion/pull/1070
- **Demo Video (1080p, 2:44):** https://youtu.be/4zt9YGXzgrU
