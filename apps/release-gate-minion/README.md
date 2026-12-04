# ReleaseGate Minion (`openminion==0.1.25`)

**A Pre-Release Readiness, Secret-Hygiene, and Human-Approval Agent for Open-Source & Cortensor Builder Repositories.**

[![License: MIT](https://img.shields.io/badge/License-MIT-0B5FFF.svg)](./LICENSE)
[![OpenMinion SDK](https://img.shields.io/badge/OpenMinion-0.1.25-0F172A.svg)](https://github.com/openminion/openminion)
[![Cortensor Hackathon #5](https://img.shields.io/badge/Cortensor-Hackathon%20%235-0E8A50.svg)](https://dorahacks.io/hackathon/2418/detail)

- **Interactive Web Run Inspector (Live Telemetry & Building-Block Scorecard):** https://webinstudio-plugins.github.io/release-gate-minion/
- **Demo Video (1080p HD, 1:59):** https://youtu.be/KC9CbWLDLng
- **Public Source Repository:** https://github.com/webinstudio-plugins/release-gate-minion
- **Required Hackathon Docs:** [`BUILDING_BLOCKS_TESTED.md`](./BUILDING_BLOCKS_TESTED.md) · [`WHAT_WE_LEARNED.md`](./WHAT_WE_LEARNED.md)

---

## Why ReleaseGate Minion?

Before pushing a Cortensor community app or open-source release tag, builders repeatedly get tripped up by avoidable mistakes: committed `.env` files or hardcoded tokens, `0.0.0.0` wildcard binds, missing MIT `LICENSE` or Hackathon submission docs (`BUILDING_BLOCKS_TESTED.md` / `WHAT_WE_LEARNED.md`), version drift between `PROJECTS.yml` and `CHANGELOG.md`, or unpinned dependencies.

**ReleaseGate Minion** automates that pre-release checklist inside **OpenMinion `0.1.25`**, separating **auto-allowed read-only inspection tools** from **human-approval-gated repository writes** (`approval_callback`), returning a **Pydantic-validated `ReleaseVerdict`**, and exporting rich OpenMinion runtime telemetry (`llm_call_counts_by_purpose`, `tool_calls_cumulative`, streaming `PhaseStatus` events, and `approval_events`).

---

## OpenMinion 0.1.25 SDK Workflow

1. **Bootstrap (`APIRuntime.from_config_path`):** Loads a post-CSC `agents` catalog (`release_gate` + `security_reviewer`) from `configs/ollama.json` (free local `qwen2.5:3b`) or `configs/cortensor.json` (drop-in Cortensor Router / Portal profile).
2. **Turn 1 — Read-Only Inspection + Typed Verdict (`Agent.run_stream`, `output_type=ReleaseVerdict`):**
   - Calls three `@openminion.tool(min_scope="READ_ONLY", idempotent=True)` tools automatically without user confirmation: `inspect_repo_manifest`, `scan_secrets_and_hygiene`, and `check_release_docs`.
   - Emits live `PhaseStatus` and `tool_started` streaming events via `on_delta`.
   - Coerces the final verdict into Pydantic `ReleaseVerdict` (`APPROVE_RELEASE` / `NEEDS_CHANGES` / `BLOCK_RELEASE`).
3. **Optional Peer Delegation (`Handoff`):** Delegates critical secret-leak cases to `security_reviewer` via `transfer_to_security_reviewer`.
4. **Turn 2 — Policy-Gated Write (`min_scope="WRITE_SAFE"`, `approval_callback`):**
   - Attempts `write_release_brief` to persist `RELEASE_GATE_REPORT.md`.
   - OpenMinion's `action_policy` pauses and invokes `approval_callback(tool_name, args, approval_id)`. Passing `--approve-writes` approves and writes the file; omitting it denies and blocks disk mutation cleanly.
5. **Turn 3 — Multi-Turn Session Continuity (`session_id` + `thread_id`):** Reuses the active thread with zero tools to verify cross-turn recall.

---

## Quick Start (100% Reproducible on Local Ollama or Cortensor Router)

### 1. Install
```bash
git clone https://github.com/webinstudio-plugins/release-gate-minion.git
cd release-gate-minion
python -m venv .venv
# Windows: .venv\Scripts\activate   |   macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Run Unit Tests (`7/7` Passing)
```bash
pytest -v
```

### 3. Run Real Model-Backed Audits (Local Ollama `qwen2.5:3b`)
```bash
ollama pull qwen2.5:3b

# Audit a repo with leaked .env + hardcoded key (BLOCK_RELEASE, write gate DENIED)
python release_gate_minion.py --repo samples/leaked-token-router --save-run runs/run_01_leaked_denied.json

# Audit a clean Cortensor plugin (APPROVE_RELEASE, write gate APPROVED -> creates RELEASE_GATE_REPORT.md)
python release_gate_minion.py --repo samples/clean-cortensor-plugin --approve-writes --save-run runs/run_02_clean_approved.json

# Audit an incomplete hackathon repo (NEEDS_CHANGES, read-only)
python release_gate_minion.py --repo samples/incomplete-hackathon-app --no-write --save-run runs/run_03_incomplete_readonly.json

# Reproduce OpenMinion 0.1.25 typed-output + approval-denial rough edge
python repro/approval_denied_typed_output.py

# Probe unreachable-provider error behavior
python release_gate_minion.py --probe-provider-error
```

### 4. Switch to Cortensor Router / Portal
Set `CORTENSOR_API_KEY` and point `--config` to the included Cortensor profile:
```bash
export CORTENSOR_API_KEY="your-cortensor-api-key"
python release_gate_minion.py --config configs/cortensor.json --repo samples/clean-cortensor-plugin
```

---

## Verified Live Run Summary (`openminion==0.1.25`, `qwen2.5:3b` on RTX 5060)

| Run Artifact | Target Sample | Verdict | Score | Tools Called | Approval Gate | Turn 1 Latency |
| --- | --- | --- | --- | --- | --- | --- |
| [`runs/run_01_leaked_denied.json`](./runs/run_01_leaked_denied.json) | `leaked-token-router` | `BLOCK_RELEASE` | `25/100` | `3/3` (`0` errors) | `write_release_brief` **DENIED** | `12.0s` (`8` LLM calls) |
| [`runs/run_02_clean_approved.json`](./runs/run_02_clean_approved.json) | `clean-cortensor-plugin` | `APPROVE_RELEASE` | `100/100` | `3/3` (`0` errors) | `write_release_brief` **APPROVED** (`RELEASE_GATE_REPORT.md` written) | `11.8s` (`8` LLM calls) |
| [`runs/run_03_incomplete_readonly.json`](./runs/run_03_incomplete_readonly.json) | `incomplete-hackathon-app` | `NEEDS_CHANGES` | `25/100` | `3/3` (`0` errors) | Skipped (`--no-write`) | `10.2s` (`9` LLM calls) |
| [`runs/repro_01_approval_denied_typed.json`](./runs/repro_01_approval_denied_typed.json) | Minimal repro | `AgentOutputValidationError` | — | `demo_write_action` | **DENIED** | Reproduces typed-denial crash |
| [`runs/repro_02_provider_error.json`](./runs/repro_02_provider_error.json) | Unreachable port `19999` | `TurnTimeoutError` | — | `0` | — | `5.9s` (retry until timeout) |

---

## Key Files
- [`release_gate_minion.py`](./release_gate_minion.py) — Main OpenMinion `0.1.25` agent orchestrator & CLI
- [`tools_impl.py`](./tools_impl.py) — 4 custom `@openminion.tool` definitions (`READ_ONLY` + `WRITE_SAFE`)
- [`configs/ollama.json`](./configs/ollama.json) & [`configs/cortensor.json`](./configs/cortensor.json) — Validated `OpenMinionConfig` profiles
- [`BUILDING_BLOCKS_TESTED.md`](./BUILDING_BLOCKS_TESTED.md) — 9-block empirical scorecard
- [`WHAT_WE_LEARNED.md`](./WHAT_WE_LEARNED.md) — 6 actionable engineering recommendations for OpenMinion & Cortensor
- [`repro/approval_denied_typed_output.py`](./repro/approval_denied_typed_output.py) — Minimal SDK rough-edge reproduction
- [`tests/test_release_gate.py`](./tests/test_release_gate.py) — 7 unit tests

---

## License

MIT License — see [`LICENSE`](./LICENSE).
