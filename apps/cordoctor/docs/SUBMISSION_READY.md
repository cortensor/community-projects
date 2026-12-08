# Cortensor Hackathon #5 — Ready-to-Submit Package (`CorDoctor v0.2.0`)

This file contains copy-pasteable text for both your **DoraHacks BUIDL** submission and the **Hackathon #5 Pull Request** to `cortensor/community-projects` (`apps/cordoctor/`).

---

## 1. Key Live Links

- **Public Source Repository (`v0.2.0`, MIT):** https://github.com/pandu926/cordoctor
- **Zero-Install Interactive HTML Workbench (Live HTTP 200):** https://htmlpreview.github.io/?https://github.com/pandu926/cordoctor/blob/main/docs/index.html (source: [`docs/index.html`](index.html))
- **1–5 Minute Editorial Demo Video (`v0.2.0`, 1080p Narrated MP4):**
  - Direct MP4: https://github.com/pandu926/cordoctor/releases/download/v0.2.0/cordoctor_v0.2.0_demo.mp4
  - GitHub Release (`v0.2.0`): https://github.com/pandu926/cordoctor/releases/tag/v0.2.0
- **OpenMinion Fork (Starred & Cloned):** https://github.com/pandu926/openminion
- **Building Blocks Tested (`0.1.22 → 0.1.25`):** https://github.com/pandu926/cordoctor/blob/main/docs/BUILDING_BLOCKS_TESTED.md
- **What We Learned (Actionable SDK Feedback):** https://github.com/pandu926/cordoctor/blob/main/docs/WHAT_WE_LEARNED.md
- **Upstream Bug Reports & Fix PRs (Bonus — 1 Merged & Shipped + 2 Maintainer-Verified Active PRs):**
  - Issue [`#766`](https://github.com/openminion/openminion/issues/766) → **Merged PR [`#771`](https://github.com/openminion/openminion/pull/771)** (`3034d440`, shipped in `openminion 0.1.23`)
  - Issue [`#1028`](https://github.com/openminion/openminion/issues/1028) → **PR [`#1033`](https://github.com/openminion/openminion/pull/1033)** (`probe_provider_session` Cortensor env overrides)
  - Issue [`#1029`](https://github.com/openminion/openminion/issues/1029) → **Merged PR [`#1034`](https://github.com/openminion/openminion/pull/1034)** (`dev` `a2f7d043`, 18/18 CI green — `session_timeline` durable approval projection)

---

## 2. DoraHacks BUIDL Form Fields

- **Project Name:** `CorDoctor`
- **Tagline:** Cortensor & OpenMinion 0.1.25 Runtime Diagnostics, PoI/SLA Consensus Probing, Manifest Plugin & Approval-Gated Remediation Agent
- **GitHub Link:** `https://github.com/pandu926/cordoctor`
- **Demo Video Link:** `https://github.com/pandu926/cordoctor/releases/download/v0.2.0/cordoctor_v0.2.0_demo.mp4`
- **Interactive Workbench:** `https://htmlpreview.github.io/?https://github.com/pandu926/cordoctor/blob/main/docs/index.html`
- **Track / Tags:** `OpenMinion 0.1 Python SDK`, `Cortensor`, `Proof-of-Inference`, `Agentic Diagnostics`, `Developer Tooling`

### Project Description (Copy-Paste Markdown)

**CorDoctor (`v0.2.0`)** is a local-first runtime diagnostics, **Proof-of-Inference (PoI) & SLA endpoint probing**, and **approval-gated remediation** agent built natively on the **OpenMinion `0.1.25` Python SDK** (MIT License) for **Cortensor Network** and **OpenMinion** builders.

#### Problem Solved
Builders running OpenMinion `0.1.x` against **Cortensor Router v2** (`/api/v2/completions`), **Cortensor Portal** (`/v1`), or OpenAI-compatible backends hit recurring operational failures:
- Divergent/Byzantine miner outputs across redundant PoI rounds (`poi_agreement < 0.75`), intermittent `EMPTY_URN_CONTENT` HTTP 502 responses, and tail-latency SLA breaches.
- Cortensor completion `session_id: 0` mismatches between `.env` and `agents.json`, insufficient `timeout_seconds` headroom (`< precommit_timeout_seconds + 60`), or aggressive `gateway.api_turn_timeout_seconds`.
- Plaintext `api_key` values committed in `agents.json`, unignored `.env` files, or non-portable `storage.path` values (including the `storage.path=""` SQLite crash we reported in `OpenMinion/openminion#766` and fixed upstream in merged PR `#771`, shipped in `openminion 0.1.23`).

#### OpenMinion `0.1.25` SDK Workflow (14 Surfaces Exercised)
1. **Shared `APIRuntime` + Reusable Manifest Plugin (`plugins/cordoctor_plugin.py`):** Boots via `APIRuntime.from_config_path()` with SHA-256 verified manifest discovery (`OPENMINION_PLUGIN_PATHS`, `ToolFamilySpec`, `REGISTRAR = build_registrar(...)`) natively exposing `plugin.cordoctor.inspect_workspace` and `plugin.cordoctor.probe_poi_sla`.
2. **Cortensor Router v2 / Portal PoI & SLA Probe + Deterministic Local Simulator:** Probes live or locally simulated endpoints (`healthy`, `poi_drift`, `empty_urn_timeout`, `sla_degraded`) across redundant rounds to score `p50`/`p95` latency, `EMPTY_URN_CONTENT` rate, and pairwise token-cosine PoI consensus with canonical SHA-256 digests.
3. **Stage 1 — Read-Only Inspection (`Agent.run_stream` + 6 `READ_ONLY` `@tool`s):** Runs automatic inspection without prompting while redacting all secrets.
4. **Stage 2 — Bounded Security Delegation (`subagent`):** Spawns `cortensor_security_auditor` with `timeout_seconds` and typed Pydantic `SecurityAuditSummary`.
5. **Stage 3 — Typed Synthesis & Portable Memory (`Agent(output_type=DoctorReport)` + `MemoryBundle`):** Produces a validated `DoctorReport` in the shared `session_id` and matches recurring incident fingerprints against `MemoryBundle` runbooks.
6. **Stage 4a — Approval-Gated Remediation (`WRITE_SAFE` + `dangerous=True`, `approval_callback`):** Pauses at OpenMinion's policy gate (`allow_once` vs `deny`), creates `.bak` backups, heals `agents.json`/`.env`/`.gitignore`, and writes SHA-256 signed `router_quarantine.json` directives when PoI drift is confirmed.
7. **Stage 4b — Same-Session Verification, `0.1.25` Session Timeline & Zero-Install HTML Workbench:** Verifies resolution (`VerificationReport`), extracts `build_timeline` / `ControlPlaneAuditLog` telemetry, computes canonical `receipt_sha256`, and exports `docs/index.html`.

---

## 3. `cortensor/community-projects` PR Title & Body Template

- **PR Title:** `[Hackathon #5] feat(apps): add cordoctor (v0.2.0, MIT, openminion==0.1.25)`

```markdown
# Cortensor Hackathon #5 Submission: CorDoctor (`v0.2.0`, MIT, `openminion==0.1.25`)

## Summary
Adds `apps/cordoctor` (`v0.2.0`, MIT License, verified on **`openminion==0.1.25`**) — a local-first Cortensor & OpenMinion runtime diagnostics, Proof-of-Inference (PoI) & SLA consensus probing, reusable manifest plugin, and approval-gated remediation agent.

## Key Links
- **Standalone Repository:** https://github.com/pandu926/cordoctor
- **Zero-Install Interactive HTML Workbench:** https://htmlpreview.github.io/?https://github.com/pandu926/cordoctor/blob/main/docs/index.html (`apps/cordoctor/docs/index.html`)
- **Editorial Demo Video (`v0.2.0`, 1080p narrated):** https://github.com/pandu926/cordoctor/releases/download/v0.2.0/cordoctor_v0.2.0_demo.mp4
- **Building Blocks Tested (`0.1.22 → 0.1.25`):** `apps/cordoctor/docs/BUILDING_BLOCKS_TESTED.md`
- **What We Learned (Actionable SDK Feedback):** `apps/cordoctor/docs/WHAT_WE_LEARNED.md`
- **Bonus — Upstream OpenMinion Bug Reports & Fix PRs:**
  - **Merged & Shipped (`openminion 0.1.23`):** Issue https://github.com/openminion/openminion/issues/766 · Fix PR https://github.com/openminion/openminion/pull/771 (`3034d440`, 18/18 CI green)
  - **Maintainer-Verified & Open on `dev`:** Issue https://github.com/openminion/openminion/issues/1028 · Fix PR https://github.com/openminion/openminion/pull/1033
  - **Merged to `dev` (`a2f7d043`, 18/18 CI green):** Issue https://github.com/openminion/openminion/issues/1029 · Fix PR https://github.com/openminion/openminion/pull/1034

## Verification
- **Offline & `0.1.25` SDK Contract Suite:** `pytest -m "not live" -v` → **17 passed** (no API key required)
- **Zero-API-Key PoI/SLA Router v2 Simulator:** `cordoctor probe-router --sim-profile poi_drift` & `--sim-profile healthy`
- **Real Model-Backed Live Runs on `openminion==0.1.25`:** Sanitized SHA-256 receipts in `apps/cordoctor/evidence/` (`demo_poi_drift_quarantine_run.json`, `demo_cortensor_router_run.json`, `demo_policy_denied_run.json`, `demo_recurring_memory_match.json`, `runtime_xray_probe.json`)
```
