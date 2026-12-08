# CorDoctor v0.2.0 — Cortensor & OpenMinion `0.1.25` Runtime Diagnostics, PoI Probe & Remediation Agent

[![CI](https://github.com/pandu926/cordoctor/actions/workflows/ci.yml/badge.svg)](https://github.com/pandu926/cordoctor/actions/workflows/ci.yml)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![OpenMinion 0.1.25](https://img.shields.io/badge/OpenMinion_SDK-0.1.25-0ea5e9)
[![Upstream PR #771 Merged](https://img.shields.io/badge/OpenMinion_PR_%23771-Merged_%26_Shipped_v0.1.23-22c55e)](https://github.com/openminion/openminion/pull/771)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

> **Cortensor Hackathon #5 Submission (`v0.2.0`)** · Built & verified natively on **`openminion==0.1.25`** · **Reusable Manifest Plugin (`plugin.cordoctor.*`)** · **Upstream Fix PR [`#771`](https://github.com/openminion/openminion/pull/771) Merged & Shipped in `openminion 0.1.23`** · MIT Licensed

**CorDoctor** is a local-first runtime diagnostics, **Proof-of-Inference (PoI) & SLA endpoint probing**, and **approval-gated remediation** agent built natively on the **OpenMinion `0.1.25` Python SDK** for **Cortensor Network** and **OpenMinion** builders.

When a developer's `agents.json`, `.env`, Cortensor Router v2 (`/api/v2/completions`) or Portal (`/v1`) endpoint degrades or drifts, CorDoctor:
1. Probes live or locally simulated Cortensor endpoints across redundant rounds to measure **`p50`/`p95` SLA latency**, **`EMPTY_URN_CONTENT`** failures, and **pairwise token-cosine PoI consensus agreement**.
2. Inspects workspace configs, `.env`/`.gitignore` secret hygiene, and runtime logs with `READ_ONLY` `@tool`s (also packaged as a **reusable OpenMinion `0.1.25` manifest plugin** loadable via `OPENMINION_PLUGIN_PATHS`).
3. Delegates credential & policy auditing to a bounded `subagent`, synthesizes a typed Pydantic `DoctorReport`, and matches recurring incident signatures against a portable `MemoryBundle`.
4. Gates disk mutations (`agents.json` repairs + **SHA-256 signed `router_quarantine.json`** directives) behind OpenMinion's **`WRITE_SAFE` + `dangerous=True`** `action_policy` / `approval_callback` gate (with automatic `.bak` backups).
5. Verifies resolution in the **same durable `session_id`**, extracts OpenMinion `0.1.25`'s native **Session Timeline (`build_timeline`)** & **ControlPlane Durable Audit** telemetry, signs the receipt with a canonical **SHA-256 digest**, and exports a **Zero-Install Interactive HTML Diagnostic Workbench**.

### Interactive Workbench & Demo Video
- **Zero-Install Interactive HTML Workbench (Live HTTP 200):** [Open Live Workbench](https://htmlpreview.github.io/?https://github.com/pandu926/cordoctor/blob/main/docs/index.html) (source: [`docs/index.html`](docs/index.html))
- **Demo Video (`v0.2.0` · 1080p Narrated Editorial Run):** [Download MP4 (`cordoctor_v0.2.0_demo.mp4`)](https://github.com/pandu926/cordoctor/releases/download/v0.2.0/cordoctor_v0.2.0_demo.mp4) · [Release `v0.2.0`](https://github.com/pandu926/cordoctor/releases/tag/v0.2.0)
- **Upstream OpenMinion Contributions (Bonus — 1 Merged & Shipped + 2 Maintainer-Invited Active PRs):**
  - **Shipped in `openminion 0.1.23`:** Issue [`#766`](https://github.com/openminion/openminion/issues/766) → **Merged PR [`#771`](https://github.com/openminion/openminion/pull/771)** (`3034d440`, 18/18 CI green) — literal empty `storage.path=""` default resolution.
  - **Maintainer-Verified & Submitted to `dev`:** Issue [`#1028`](https://github.com/openminion/openminion/issues/1028) → **PR [`#1033`](https://github.com/openminion/openminion/pull/1033)** — Cortensor env overrides in `probe_provider_session()` (`doctor`, `/health`, `onboarding`).
  - **Merged to `dev` (`a2f7d043`, 18/18 CI green):** Issue [`#1029`](https://github.com/openminion/openminion/issues/1029) → **PR [`#1034`](https://github.com/openminion/openminion/pull/1034)** — bounded `approval.requested` / `approval.resolved` projection in `session_timeline`.

---

## Why CorDoctor?

During **Cortensor Mainnet Full Alpha**, builders wiring OpenMinion `0.1.x` to **Cortensor Router v2** (`/api/v2/completions`), **Cortensor Portal** (`/v1`), or custom OpenAI-compatible backends routinely encounter:
- **PoI consensus drift & off-chain URN stalls:** Divergent Byzantine/drifting miner outputs across redundant rounds (`poi_agreement < 0.75`), intermittent `EMPTY_URN_CONTENT` HTTP 502 responses, or tail-latency SLA breaches (`p95 > threshold`).
- **Cortensor completion session & timeout traps:** `session_id: 0` in `agents.json` while `CORTENSOR_SESSION_ID` lives in `.env` (still ignored by `openminion doctor`'s `probe_provider_session` in `0.1.25`), `timeout_seconds < precommit_timeout_seconds + 60`, or `gateway.api_turn_timeout_seconds` expiring mid-turn.
- **Portability & SQLite startup footguns:** Host-specific `/Users/...` paths baked by `openminion setup`, or `storage.path: ""` crashing `openminion<=0.1.22` (which we fixed upstream in `0.1.23` via PR `#771`).
- **Credential & channel hygiene:** Plaintext `api_key` values committed in `agents.json`, unignored `.env` files, or missing `console` channel routing.

---

## OpenMinion `0.1.25` SDK Architecture & Workflow

```mermaid
flowchart TD
    CLI["cordoctor CLI (demo | diagnose | heal | probe-router | runtime-xray | export-workbench)"] --> RT["Shared APIRuntime.from_config_path() + Manifest Plugin (plugin.cordoctor.*)"]
    RT --> POI["Pre-Stage PoI/SLA Probe: /api/v2/completions or /v1 (p50/p95, EMPTY_URN, Cosine PoI)"]
    POI --> S1["Stage 1: Agent.run_stream() + @tool(min_scope='READ_ONLY', idempotent=True)"]
    S1 --> S2["Stage 2: subagent(inspector, output_type=SecurityAuditSummary)"]
    S2 --> S3["Stage 3: Agent(output_type=DoctorReport, session_id=shared) + MemoryBundle Lookup"]
    S3 --> GATE{"Stage 4a: OpenMinion WRITE_SAFE + dangerous=True Approval Gate"}
    GATE -- "allow_once" --> FIX["apply_workspace_remediation (.bak backup + config patch + SHA-256 router_quarantine.json)"]
    GATE -- "deny" --> STOP["Safe Abort (respond_kind='policy_confirmation_prompt')"]
    FIX --> S4B["Stage 4b: Same-Session VerificationReport + Save MemoryBundle + 0.1.25 Session Timeline + HTML Workbench"]
```

### OpenMinion `0.1.25` Building Blocks Exercised (14 Surfaces)
1. **`APIRuntime` (`openminion.APIRuntime`):** Shared runtime with `runtime_posture()`, `capability_report()`, `capability_runtime_diagnostics()`, `tool_inventory_report()`, `durable_audit_log` (`ControlPlaneAuditLog`), and `submit_turn()` → `RuntimeTurnHandle.stream()`.
2. **Reusable Manifest Plugin (`plugins/cordoctor_plugin.py` + `plugins/cordoctor_plugin.manifest.json`):** Declarative `ToolFamilySpec` + `REGISTRAR = build_registrar(...)` with verified SHA-256 checksum, natively mounted via `OPENMINION_PLUGIN_PATHS` exposing `plugin.cordoctor.inspect_workspace` and `plugin.cordoctor.probe_poi_sla`.
3. **Permission-Scoped `@tool`s (`openminion.tool`):** 6 `READ_ONLY` + `idempotent=True` diagnostic/PoI tools vs 1 `WRITE_SAFE` + `dangerous=True` remediation tool gated by `approval_callback`.
4. **Bounded Delegation (`openminion.subagent`):** Spawns `cortensor_security_auditor` with `timeout_seconds` and typed `SecurityAuditSummary` output.
5. **Durable Sessions, Native `0.1.25` Session Timeline & `MemoryBundle`:** Uses shared `session_id`, extracts `openminion.cli.presentation.session_timeline` (`build_timeline`, `timeline_payload`) + `group_approval_events`, and persists verified runbooks via `openminion.MemoryBundle`.
6. **Typed Pydantic Outputs & Error Contracts:** `DoctorReport`, `SecurityAuditSummary`, `VerificationReport`, plus `AgentOutputValidationError`, `ProviderError`, and `TurnTimeoutError`.

---

## Quick Start & Reproducible Setup

### 1. Install
```bash
git clone https://github.com/pandu926/cordoctor.git
cd cordoctor
python3 -m venv .venv
source .venv/bin/activate
pip install -U pip
pip install -e ".[dev]"
```

### 2. Zero-API-Key Verification (Instant for Judges — No Credentials Required!)
Run the full deterministic test suite (17 tests covering `openminion==0.1.25`, our shipped PR `#771`, all 4 scenarios, all 4 Cortensor Router v2 simulator profiles, SHA-256 quarantine, and native `APIRuntime` manifest plugin mounting) AND probe the local Cortensor Router v2 simulator directly:

```bash
# 17 deterministic offline & OpenMinion 0.1.25 contract tests:
pytest -m "not live" -v

# Standalone zero-API-key Cortensor Router v2 PoI/SLA probes:
cordoctor probe-router --sim-profile healthy
cordoctor probe-router --sim-profile poi_drift
cordoctor probe-router --sim-profile empty_urn_timeout
cordoctor probe-router --sim-profile sla_degraded

# Regenerate the Zero-Install Interactive HTML Workbench:
cordoctor export-workbench --evidence-dir evidence --output docs/index.html
```

### 3. Live LLM End-to-End Runs (Real Model-Backed)
Copy `.env.example` to `.env` and configure either **Cortensor Portal/Router** or any **OpenAI-compatible** endpoint:
```bash
cp .env.example .env
```

```bash
# Flagship v0.2.0 demo: PoI Consensus Drift -> Diagnose -> Approve -> SHA-256 Quarantine + Heal -> Verify:
cordoctor demo --scenario poi-consensus-drift --router-sim poi_drift --approval allow_once \
  --json-out evidence/demo_poi_drift_quarantine_run.json --html-out docs/latest_run.html

# Config & timeout remediation demo:
cordoctor demo --scenario cortensor-router-broken --approval allow_once

# Policy denial demo (proves OpenMinion blocks WRITE_SAFE dangerous @tool when denied):
cordoctor demo --scenario secret-leak-and-storage-crash --approval deny

# Inspect OpenMinion 0.1.25 runtime, mounted manifest plugin tools, & RuntimeTurnHandle stream:
cordoctor runtime-xray --stream-probe

# Full test suite including live LLM end-to-end healing test:
pytest -v
```

### 4. Use CorDoctor as a Reusable OpenMinion `0.1.25` Manifest Plugin
Any OpenMinion `0.1.25` project can mount CorDoctor's read-only tools directly:
```bash
export OPENMINION_PLUGIN_PATHS="/path/to/cordoctor/plugins"
# Add "cordoctor" to "enabled_plugins" in agents.json -> mounts:
#   - plugin.cordoctor.inspect_workspace
#   - plugin.cordoctor.probe_poi_sla
```

---

## Hackathon #5 Submission Artifacts

| Checklist Requirement | Location in Repository |
| :--- | :--- |
| **OpenMinion `0.1.25` SDK Workflow Explanation** | [README.md](#openminion-0125-sdk-architecture--workflow) & [`src/cordoctor/engine.py`](src/cordoctor/engine.py) |
| **Zero-Install Interactive HTML Workbench** | [Open Live Workbench](https://htmlpreview.github.io/?https://github.com/pandu926/cordoctor/blob/main/docs/index.html) · [`docs/index.html`](docs/index.html) |
| **1–5 Minute Editorial Demo Video (`v0.2.0`, 1080p)** | [Release `v0.2.0`](https://github.com/pandu926/cordoctor/releases/tag/v0.2.0) · [Direct MP4](https://github.com/pandu926/cordoctor/releases/download/v0.2.0/cordoctor_v0.2.0_demo.mp4) |
| **Reusable Manifest Plugin (`0.1.25`)** | [`plugins/cordoctor_plugin.py`](plugins/cordoctor_plugin.py) · [`plugins/cordoctor_plugin.manifest.json`](plugins/cordoctor_plugin.manifest.json) |
| **Building Blocks Tested (`0.1.22 → 0.1.25`)** | [`docs/BUILDING_BLOCKS_TESTED.md`](docs/BUILDING_BLOCKS_TESTED.md) |
| **What We Learned (Actionable Feedback)** | [`docs/WHAT_WE_LEARNED.md`](docs/WHAT_WE_LEARNED.md) |
| **Upstream Bug Reports & Fix PRs (Bonus)** | **2 Merged PRs:** [`#766`](https://github.com/openminion/openminion/issues/766) / [`#771`](https://github.com/openminion/openminion/pull/771) (shipped `v0.1.23`) & [`#1029`](https://github.com/openminion/openminion/issues/1029) / [`#1034`](https://github.com/openminion/openminion/pull/1034) (merged to `dev` `a2f7d043`) · **Active PR:** [`#1028`](https://github.com/openminion/openminion/issues/1028) / [`#1033`](https://github.com/openminion/openminion/pull/1033) |
| **Sanitized Live Run Evidence (`JSON`)** | [`evidence/`](evidence/) (`demo_poi_drift_quarantine_run.json`, `demo_cortensor_router_run.json`, `demo_policy_denied_run.json`, `demo_recurring_memory_match.json`, `runtime_xray_probe.json`) |
| **Automated Reproducible Tests** | [`tests/test_cordoctor.py`](tests/test_cordoctor.py) (`17 offline + 1 live`) |
| **Project Status & Release Notes** | [`STATUS.md`](STATUS.md) · [`RELEASE.md`](RELEASE.md) |

---

## External Dependencies & Security Hygiene
- **Runtime dependencies:** `openminion>=0.1.25,<0.2.0`, `pydantic>=2.7.0`, `rich>=13.7.0` (dev: `pytest>=8.0.0`).
- **Secret safety:** Credentials are read exclusively from environment variables via `api_key_env`. All tool outputs, config diffs, logs, JSON receipts, and HTML workbenches pass through `redact_secrets()`.

## License
Licensed under the [MIT License](LICENSE).
