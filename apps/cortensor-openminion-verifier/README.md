# Cortensor OpenMinion Verifier

**Decentralized Multi-Node Proof-of-Inference (PoI) Verification Agent & OpenMinion `0.1.25` SDK Engineering Evaluation Suite** — built for **Cortensor Hackathon #5** (`https://dorahacks.io/hackathon/2418/detail`).

> **Zero external dependencies to run locally or replay traces** · **Full live Cortensor Portal & direct Router v2 support** · **17/17 passing automated `unittest` tests** · **Line-verified audit of 10 OpenMinion `0.1.25` building blocks + 7 actionable bug/DX reports**.

---

## Why This Exists

Decentralized inference networks like **Cortensor** dispatch LLM tasks across independent community miner nodes. Relying on a single miner completion exposes autonomous agents to silent hallucinations, missing citations, off-chain URN delays, or Byzantine verdict flips.

**Cortensor OpenMinion Verifier** uses **OpenMinion `0.1.25`** agent abstractions (`Agent`, `APIRuntime`, `@tool(min_scope="READ_ONLY", idempotent=True)`, bounded `subagent()`, policy-gated `Handoff`, and `openminion.turn-stream.v1` event traces) to:

1. **Fan out** structured verification tasks concurrently across `N` Cortensor worker sessions (`CORTENSOR_SESSION_IDS` / `CORTENSOR_SESSION_PARALLEL_REQUESTS`).
2. **Compute an `N×N` Pairwise Semantic Similarity Matrix** combining normalized term-frequency cosine similarity, exact verdict agreement, and citation Jaccard overlap.
3. **Grade every miner output** on a 0–100 structured rubric (JSON schema validity, evidence citations, reasoning depth, and Byzantine-resilient peer consensus).
4. **Isolate Byzantine / rogue outliers** (verdict divergence, low peer similarity, missing citations, provider errors, or `> 2.2×` latency anomalies) and synthesize a verified quorum output with deterministic JSON traces (`runs/sample_trace.json`).
5. **Audit & patch real OpenMinion `0.1.25` building blocks** — see [`BUILDING_BLOCKS_TESTED.md`](./BUILDING_BLOCKS_TESTED.md) and [`WHAT_WE_LEARNED.md`](./WHAT_WE_LEARNED.md).

---

## Screenshots (Real `1280×720` Web Inspector Captures)

### 1. OpenMinion `0.1.25` Multi-Node PoI Workflow & `openminion.turn-stream.v1` Trace
![OpenMinion Workflow & Turn Stream](docs/screenshot-workflow.png)

### 2. `N×N` Pairwise Semantic Consensus Matrix, Rubric Grades & Outlier Isolation
![PoI Consensus Matrix & Rubric](docs/screenshot-consensus.png)

### 3. OpenMinion `0.1.25` Building Blocks Tested & Confirmed Bug Reports
![Building Blocks Tested & Bug Audit](docs/screenshot-feedback.png)

---

## Architecture & OpenMinion SDK Usage

```text
                       ┌───────────────────────────────────────┐
                       │  OpenMinion Agent ("poi_coordinator") │
                       │  • 4 @tool(min_scope="READ_ONLY")     │
                       │  • APIRuntime + idempotency_key       │
                       └──────────────────┬────────────────────┘
                                          │
          ┌───────────────────────────────┼───────────────────────────────┐
          ▼                               ▼                               ▼
  subagent("miner_probe_0")      subagent("miner_probe_1..3")     subagent("miner_probe_4")
  Cortensor Node sg1 (s=101)     Cortensor Nodes eu2/us4/jp3      Cortensor Node rogue9 (s=105)
  (Portal /v1 or Router /v2)     (includes URN retry recovery)    (flagged as Byzantine outlier)
          └───────────────────────────────┬───────────────────────────────┘
                                          ▼
                   N×N Pairwise Consensus Matrix + Rubric Grader
                                          │
                                          ▼  Handoff("transfer_to_rubric_auditor")
                                          │  + explicit approval_callback policy gate
                       ┌───────────────────────────────────────┐
                       │   Peer Agent ("rubric_auditor")       │
                       │   output_type=dict → PoI PASS/FAIL    │
                       └──────────────────┬────────────────────┘
                                          ▼
                   runs/sample_trace.json + Web Inspector (:3199)
```

### Real OpenMinion `0.1.25` Primitives Exercised
- **`agent/sdk_bridge.py`**: Mirrors OpenMinion `0.1.25` public contracts (`Agent`, `APIRuntime`, `RuntimeTurnHandle`, `TurnChunk`, `Handoff`, `subagent`, `SubagentRunContext`, `@tool`, `ProviderError`, `TurnTimeoutError`, `AgentOutputValidationError`), supporting native `openminion>=0.1.25` on Python 3.11+ (`OPENMINION_USE_NATIVE_RUNTIME=1`) AND zero-dependency deterministic execution on Python 3.9+.
- **`agent/cortensor_client.py`**: Supports both **Cortensor Portal** (`https://api.cortensor.app/v1`, `oss-20b`) and **Cortensor Router direct** (`http://127.0.0.1:8080/api/v2/completions`, `gpt-oss-20b`), while fixing 4 verified bugs/gaps found in upstream `openminion/modules/llm/providers/cortensor/adapter.py` (URL mode classifier for `/v1/chat/completions`, parallel session fan-out, real healthcheck, and `task_id` empty-response classification).
- **`agent/scoring.py`**: Byzantine-resilient `N×N` semantic consensus engine, latency median/p95/stdev tracker, 100-point rubric grader, and multi-signal outlier isolator.
- **`ui/server.py` & `ui/index.html`**: Zero-dependency HTTP Web Inspector (`http://127.0.0.1:3199/`) with live PoI re-runs (`POST /api/run`), SVG topology & similarity heatmap, and interactive Building Blocks scorecard.

---

## Quick Start (Reproducible in < 10 Seconds)

### 1. Run Multi-Node PoI Verification (Offline Deterministic Mode — No API Key Required)
```bash
python3 -m agent.cli run \
  --scenario cortensor_poi_grounding \
  --output runs/sample_trace.json

# Inspect all 3 built-in verification scenarios:
python3 -m agent.cli run --scenario smart_contract_audit
python3 -m agent.cli run --scenario financial_risk_policy

# Deterministically replay the saved JSON trace:
python3 -m agent.cli replay --trace runs/sample_trace.json

# Run patched Cortensor healthcheck & inspect SDK building-block audit:
python3 -m agent.cli healthcheck
python3 -m agent.cli audit-sdk
```

### 2. Launch the Interactive Web Inspector (Port `3199`)
```bash
python3 -m ui.server --port 3199
# Open http://127.0.0.1:3199/
```

### 3. Run Against Live Cortensor Portal or Direct Router
Copy `.env.example` to `.env` (never commit `.env`), configure your credentials, and run with `--mode live`:
```bash
cp .env.example .env
export CORTENSOR_API_URL="https://api.cortensor.app/v1"
export CORTENSOR_API_KEY="your-cortensor-api-key"
export OPENMINION_MODEL="oss-20b"
export CORTENSOR_SESSION_IDS="101,102,103,104,105"
export CORTENSOR_SESSION_PARALLEL_REQUESTS="5"

python3 -m agent.cli healthcheck --mode live --probe-network
python3 -m agent.cli run --mode live --scenario smart_contract_audit --output runs/live_trace.json
```

### 4. Run Automated Tests (17 Tests, 100% Pass)
```bash
python3 -m unittest discover -s tests -v
```

### 5. Run via Docker
```bash
docker build -t cortensor-openminion-verifier .
docker run --rm -p 3199:3199 cortensor-openminion-verifier
```

---

## Mandatory Hackathon #5 Engineering Reports

- **[`BUILDING_BLOCKS_TESTED.md`](./BUILDING_BLOCKS_TESTED.md)** — Honest, line-referenced audit of 10 real OpenMinion `0.1.25` modules (`src/openminion/api/agent.py`, `handoff.py`, `runtime.py`, `tools/decorator.py`, `modules/llm/providers/cortensor/adapter.py`, `response_payloads.py`, `setup_catalog.py`, and `pyproject.toml`).
- **[`WHAT_WE_LEARNED.md`](./WHAT_WE_LEARNED.md)** — 7 high-signal, reproducible bug reports & DX improvements with minimal repro snippets and concrete patch proposals for the Cortensor / OpenMinion team.
- **[`DORAHACKS_SUBMISSION.md`](./DORAHACKS_SUBMISSION.md)** — Complete DoraHacks BUIDL submission packet.
- **[`demo.mp4`](./demo.mp4)** — Verified `1280×720` H.264 walkthrough video (`62s`).
