# Cortensor Proof-of-Inference Guard (`cortensor-poi-guard`)

> **Multi-Node Consensus Verification & Release-Guard Agent built natively on the OpenMinion 0.1 Python SDK (`0.1.26`) and Cortensor Router v2 / Portal.**

[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)
[![OpenMinion SDK 0.1.26](https://img.shields.io/badge/OpenMinion-0.1.26-00d4ff.svg)](https://github.com/openminion/openminion)
[![Cortensor Hackathon #5](https://img.shields.io/badge/Cortensor-Hackathon%20%235-a855f7.svg)](https://dorahacks.io/hackathon/2418/detail)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-green.svg)](https://opensource.org/licenses/Apache-2.0)

---

## Overview

When builders ship AI-backed release checks, migration audits, or production automations on decentralized inference networks, single-node responses can suffer from semantic drift, Byzantine/hallucinating miners, pending off-chain URN settlements, session saturation, or severe tail-latency spikes.

**Cortensor Proof-of-Inference (PoI) Guard** solves this with a repeatable, end-to-end **OpenMinion 0.1.26 Agent** workflow:

1. **Multi-Session Cortensor Fan-Out (`READ_ONLY`)** — Uses OpenMinion's native `CortensorProvider` to probe a pool of Cortensor sessions over HTTP (`/api/v2/completions` or Portal `/v1/chat/completions`), capturing real latency, token usage, cost estimates, off-chain URN retry recoveries, and session-pool failover events.
2. **Byzantine-Resilient PoI Consensus Scoring (`READ_ONLY`)** — Computes hybrid pairwise similarity (lexical Jaccard + bigram cosine + flattened JSON structural agreement) and isolates drifting/Byzantine miners via upper-half cluster peer support without falsely flagging honest majority nodes.
3. **Bounded Forensic Subagent Handoff (`subagent` + `Handoff`)** — Whenever Byzantine drift, quorum failure, URN retry recovery, or SLA tail-latency skew is detected, the orchestrator delegates root-cause triage to an isolated `ForensicSubagent` via OpenMinion's `subagent()` and `Handoff` APIs.
4. **Portable Audit Memory (`WRITE_SAFE`)** — Persists verification records into OpenMinion's canonical `MemoryBundle` (`memory_bundle.v1`) alongside SQLite session history and multi-turn `resume=True` continuity.
5. **Policy-Gated Release Promotion (`dangerous=True`)** — Protects irreversible release promotion behind OpenMinion's `action_policy` and `approval_callback`, automatically blocking promotion when consensus fails, Byzantine outliers exist, SLA P95 latency is breached, or an operator withholds approval.

---

## Architecture

```mermaid
flowchart LR
    U[Builder CLI / Web Dashboard] --> RT[OpenMinion 0.1.26 APIRuntime]
    RT --> OA["Orchestrator Agent\n(Agent[str, ReleaseGuardVerdict])"]
    OA -->|READ_ONLY| T1["@tool probe_cortensor_sessions"]
    T1 --> CP["OpenMinion CortensorProvider\n(/api/v2/completions & /v1/chat)"]
    CP -->|Session Pool 101,102,103 + Failover 104| R["Cortensor Router v2 / Portal\n(or Built-in Local Simulator)"]
    OA -->|READ_ONLY| T2["@tool score_consensus_quorum"]
    T2 --> CE["PoI Consensus Engine\n(Jaccard + Bigram + JSON + P50/P95)"]
    OA -->|Handoff on Drift/SLA/URN| FS["Bounded ForensicSubagent\n(openminion.subagent -> ForensicFinding)"]
    OA -->|WRITE_SAFE| T3["@tool record_verification_memory"]
    T3 --> MB["OpenMinion MemoryBundle + SQLite Sessions"]
    OA -->|dangerous=True| T4["@tool promote_release_gate"]
    T4 --> AP["OpenMinion action_policy\napproval_callback (Approve / Deny)"]
    RT --> DIAG["Runtime Diagnostics\n(posture, capability, self_model, tools)"]
```

---

## OpenMinion 0.1.26 Building Blocks Exercised

| OpenMinion Building Block | How It Is Exercised in `cortensor-poi-guard` | Source File |
| :--- | :--- | :--- |
| **`APIRuntime` & `OpenMinionConfig`** | Bootstraps real SQLite session/memory runtime with native `providers.cortensor` and `action_policy` config | [`config.py`](src/cortensor_poi_guard/config.py), [`agent.py`](src/cortensor_poi_guard/agent.py) |
| **Typed `Agent[InputT, OutputT]`** | Enforces Pydantic `ReleaseGuardVerdict` output validation & catches `AgentOutputValidationError` | [`agent.py`](src/cortensor_poi_guard/agent.py), [`schemas.py`](src/cortensor_poi_guard/schemas.py) |
| **`CortensorProvider` (Real HTTP)** | Exercises both `cortensor_completion` (`/api/v2/completions`) and `openai_chat` (`/v1/chat/completions`), off-chain URN retry waits, and session-pool failover | [`cortensor_client.py`](src/cortensor_poi_guard/cortensor_client.py), [`mock_router.py`](src/cortensor_poi_guard/mock_router.py) |
| **`@openminion.tool` + Risk Scopes** | Four custom tools spanning `READ_ONLY`, `WRITE_SAFE`, and `dangerous=True` with explicit `idempotent` flags | [`tools.py`](src/cortensor_poi_guard/tools.py) |
| **Permissions (`action_policy` + `approval_callback`)** | Auto-allows `READ_ONLY` probes, audits `WRITE_SAFE` writes, and gates `dangerous=True` promotion with approve/deny enforcement | [`agent.py`](src/cortensor_poi_guard/agent.py) |
| **Delegation (`subagent` + `Handoff`)** | Constructs bounded `ForensicSubagent` (`SubagentRunContext`, isolated transcript, `timeout_seconds=30`, typed `ForensicFinding`) exposed via `Handoff` | [`agent.py`](src/cortensor_poi_guard/agent.py) |
| **Sessions & Continuity** | Persists sessions in OpenMinion SQLite and verifies multi-turn follow-up turns with `session_id` + `resume=True` | [`agent.py`](src/cortensor_poi_guard/agent.py), [`web.py`](src/cortensor_poi_guard/web.py) |
| **Memory & Portability (`MemoryBundle`)** | Archives release audits in `memory_bundle.v1` JSON bundles with round-trip `MemoryBundle.from_json` verification and session summary checkpoints | [`tools.py`](src/cortensor_poi_guard/tools.py), [`agent.py`](src/cortensor_poi_guard/agent.py) |
| **Skills (`SKILL.md`)** | Ships a reusable Proof-of-Inference audit SOP skill | [`skills/cortensor-poi-audit/SKILL.md`](skills/cortensor-poi-audit/SKILL.md) |
| **Diagnostics Surfaces** | Exposes live `runtime_posture()`, `capability_report()`, `runtime_self_model()`, and `tool_inventory_report()` via CLI and Web Dashboard | [`agent.py`](src/cortensor_poi_guard/agent.py), [`web.py`](src/cortensor_poi_guard/web.py) |

---

## Repository Structure

```text
cortensor_hackathon5/
├── src/cortensor_poi_guard/
│   ├── __init__.py
│   ├── __main__.py            # `python -m cortensor_poi_guard`
│   ├── config.py              # App & OpenMinionConfig factory (demo & live modes)
│   ├── schemas.py             # Pydantic v2 models & ReleaseGuardVerdict output_type
│   ├── consensus.py           # Byzantine-resilient PoI consensus & P50/P95 telemetry
│   ├── mock_router.py         # Embedded local HTTP Cortensor Router v2 & Portal simulator
│   ├── cortensor_client.py    # Multi-session fan-out on real OpenMinion CortensorProvider
│   ├── tools.py               # 4 @openminion.tool functions (READ_ONLY / WRITE_SAFE / dangerous)
│   ├── agent.py               # OpenMinion APIRuntime + Agent + Handoff/subagent + policy + diagnostics
│   ├── cli.py                 # Rich Typer CLI (`demo`, `verify`, `scenarios`, `diagnostics`, `serve`)
│   ├── web.py                 # FastAPI REST backend & dashboard server
│   └── static/index.html      # Zero-build dark cyber-telemetry Web Dashboard
├── skills/cortensor-poi-audit/SKILL.md
├── tests/
│   ├── test_consensus.py
│   ├── test_cortensor_provider.py
│   ├── test_openminion_agent.py
│   └── test_web_api.py
├── .env.example
├── pyproject.toml
├── requirements.txt
├── SDK_FEEDBACK_REPORT.md     # 7 genuine, reproducible OpenMinion 0.1.26 findings & proposals
├── STATUS.md
├── RELEASE.md
└── SUBMISSION_PACK.md         # DoraHacks #2418 & community-projects PR submission bundle
```

---

## Quick Start (Zero Credentials Required)

Judges and developers can run the full stack end-to-end immediately in **Demo Mode**. Demo Mode boots a real in-process HTTP server speaking Cortensor Router v2 (`/api/v2/completions`) and Cortensor Portal (`/v1/chat/completions`), so **OpenMinion 0.1.26's real `APIRuntime`, `Agent`, `CortensorProvider`, `Handoff`, `subagent`, and `action_policy` run unmodified over real HTTP**.

### 1. Prerequisites
- Python **3.11+** (verified on Python 3.13.7 + Windows and Linux/macOS)

### 2. Install

```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# Linux / macOS:
# source .venv/bin/activate

pip install -r requirements.txt
```

### 3. Run the Interactive Web Dashboard

```bash
# Set PYTHONPATH=src (or `pip install -e . --no-deps`)
PYTHONPATH=src python -m cortensor_poi_guard serve --port 8765
```

Open **http://127.0.0.1:8765** in your browser to explore:
- **Live Verification Console**: trigger all 5 reproducible scenarios, toggle operator approval on `dangerous=True` promotion, inspect pairwise consensus matrix, Byzantine outlier badges, latency P50/P95 & token cost telemetry, OpenMinion policy timeline, ForensicSubagent handoff findings, and multi-turn session resume.
- **Run Audit History**, **OpenMinion Runtime Diagnostics**, **MemoryBundle Store**, and **Hackathon #5 SDK Findings**.

### 4. Run the CLI Demo Showcase

```bash
# Run 4 end-to-end scenarios (healthy quorum, Byzantine drift, URN retry, session failover)
PYTHONPATH=src python -m cortensor_poi_guard demo

# Run a single scenario with custom threshold or simulated operator denial
PYTHONPATH=src python -m cortensor_poi_guard verify --scenario byzantine_drift
PYTHONPATH=src python -m cortensor_poi_guard verify --scenario healthy_quorum --deny

# Inspect live OpenMinion APIRuntime diagnostics
PYTHONPATH=src python -m cortensor_poi_guard diagnostics
```

### Sample CLI Output Preview

```text
╭──────────────────── Cortensor PoI Release-Guard Verdict ────────────────────╮
│ BLOCK_RELEASE  Release: rel-2026.12-ledger-mig-0042 | Scenario: byzantine_drift
│ Consensus: 28.48%  |  Promoted: False  |  State: confirmation_denied
│ OpenMinion action_policy denied `promote_release_gate` via approval_callback.
╰─────────────────────────────────────────────────────────────────────────────╯
               Cortensor Session Samples & Telemetry
┏━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━┳━━━━━━━━━━━━━━━┳━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━┓
┃ Session ┃ Miner Node                ┃ Status ┃ Support Score ┃ Latency ┃ Flags             ┃
┡━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━╇━━━━━━━━━━━━━━━╇━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━┩
│     101 │ miner-cortensor-node-101  │ ok     │        0.7931 │   25 ms │ CANONICAL         │
│     102 │ miner-cortensor-node-102  │ ok     │        0.7931 │   34 ms │ normal            │
│     103 │ miner-cortensor-rogue-103 │ ok     │        0.0615 │   29 ms │ BYZANTINE OUTLIER │
└─────────┴───────────────────────────┴────────┴───────────────┴─────────┴───────────────────┘
╭────────── Delegated OpenMinion ForensicSubagent Finding (Handoff) ──────────╮
│ Severity: CRITICAL | Suspected Miners: miner-cortensor-rogue-103
│ Root Cause: Semantic divergence detected: rogue miner returned SAFE_NO_OP_APPROVED
│             while majority quorum flagged destructive column drop.
╰─────────────────────────────────────────────────────────────────────────────╯
```

---

## Live Mode (Cortensor Portal, Direct Router v2, Ollama, or OpenAI)

Copy `.env.example` to `.env` and switch `POI_GUARD_MODE=live`:

```bash
cp .env.example .env
```

- **Cortensor Router v2 (Direct Sessions):**
  ```env
  POI_GUARD_MODE=live
  POI_GUARD_PROVIDER=cortensor
  POI_GUARD_MODEL=gpt-oss-20b
  CORTENSOR_API_URL=http://<router-host>:8080/api/v2/completions
  CORTENSOR_API_MODE=cortensor_completion
  CORTENSOR_API_KEY=<your-router-key>
  CORTENSOR_SESSION_IDS=101,102,103
  ```
- **Cortensor Portal (Hosted OpenAI-Compatible Endpoint, e.g. Gemma / gpt-oss-20b):**
  ```env
  POI_GUARD_MODE=live
  POI_GUARD_PROVIDER=cortensor
  POI_GUARD_MODEL=gemma-3-27b-it
  CORTENSOR_API_URL=https://<portal-endpoint>/v1
  CORTENSOR_API_MODE=openai_chat
  CORTENSOR_API_KEY=<your-portal-key>
  ```

Then run:
```bash
PYTHONPATH=src python -m cortensor_poi_guard verify --mode live --prompt "Audit v2.4.0 rollout safety"
```

---

## Running Automated Tests

```bash
PYTHONPATH=src pytest -v
```

The test suite exercises:
- `tests/test_consensus.py` — Hybrid semantic consensus math, Byzantine 1-of-3 outlier isolation, failure penalty, telemetry percentiles.
- `tests/test_cortensor_provider.py` — Real OpenMinion `CortensorProvider` HTTP completion pool, off-chain URN retry recovery, session-pool failover (`101 -> 104`), and drift detection.
- `tests/test_openminion_agent.py` — Real OpenMinion `APIRuntime`, typed `Agent[str, ReleaseGuardVerdict]`, `@tool` permission scopes, `approval_callback` approve vs deny, `subagent`/`Handoff`, multi-turn `resume=True`, `MemoryBundle` round-trip, and diagnostics.
- `tests/test_web_api.py` — All FastAPI dashboard/REST endpoints and CLI commands.

---

## Hackathon #5 Feedback — OpenMinion 0.1.26 SDK Findings

While building and testing `cortensor-poi-guard` against **OpenMinion `0.1.26`** on Python 3.13 / Windows, we documented **7 concrete, reproducible findings** (including root-cause file/line pointers, reproducers, and actionable fix proposals) in **[`SDK_FEEDBACK_REPORT.md`](SDK_FEEDBACK_REPORT.md)**:

- **OM-01 (High):** `ProviderHTTPClient` (`transport/client.py:86`) uses `httpx.Client(trust_env=True)` without reading Windows `ProxyOverride`, causing `CortensorProvider`'s default `127.0.0.1:8080` router endpoint to fail with `HTTP 502` on Windows machines with system proxies.
- **OM-02 (High):** `approval_callback` returning `False` on a `dangerous=True` tool short-circuits the turn with plain prose and triggers `AgentOutputValidationError` on typed `Agent(output_type=BaseModel)` instead of feeding a structured denial back to the model or raising a dedicated `ActionDeniedError`.
- **OM-03 (Medium):** `APIRuntime.close()` leaves `.openminion/state/brain/sessions.db` open on Windows (`PermissionError: [WinError 32]`).
- **OM-04 (Medium):** `TOOL_MESSAGE_STRING_LIMIT = 1200` silently truncates JSON tool outputs mid-payload.
- **OM-05..07 (Low):** `Handoff` hardcodes `WRITE_SAFE` even for read-only subagents; `APIRuntime` loads all 106 built-in tools & 4+ LLM passes for narrow SDK agents (`CortensorProvider` also missing package-level re-export); ephemeral turns emit spurious `context selection credit failed` warnings.

See [`SDK_FEEDBACK_REPORT.md`](SDK_FEEDBACK_REPORT.md) for full reproduction steps and upstream patch sketches.
