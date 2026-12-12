# MinionAudit — Evidence-Gated OpenMinion 0.1 & Cortensor Config Auditor

[![OpenMinion SDK](https://img.shields.io/badge/openminion-0.1.26-0EA5E9)](https://github.com/openminion/openminion)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

**Built for Cortensor Hackathon #5 (OpenMinion 0.1 Python SDK).**

`MinionAudit` is a lightweight, reproducible AI agent built on the **OpenMinion 0.1.26 Python SDK** that audits Python agent repositories and Cortensor `agents.json` configurations for tool-policy gaps, hardcoded secrets, Cortensor Router/Portal misconfigurations, and real OpenMinion 0.1.x SDK pitfalls—with **evidence-gated deterministic tools**, **bounded read-only subagent cross-checking**, **Pydantic-validated verdicts**, **policy-gated report writes (`approval_callback`)**, and an **automated OpenMinion SDK compatibility & bug-reproduction probe**.

- **Demo Video (v1.0.0 Release MP4):** https://github.com/boowenchen/minion-audit/releases/download/v1.0.0/minion-audit-demo.mp4
- **SDK Workflow Walkthrough:** [`docs/SDK_WORKFLOW.md`](docs/SDK_WORKFLOW.md)
- **Building Blocks Tested:** [`BUILDING_BLOCKS_TESTED.md`](BUILDING_BLOCKS_TESTED.md)
- **What We Learned:** [`WHAT_WE_LEARNED.md`](WHAT_WE_LEARNED.md)
- **Detailed Bug Reports, Gemma 4 Findings & Verified Patches:** [`SDK_FEEDBACK_AND_TESTS.md`](SDK_FEEDBACK_AND_TESTS.md) · [`patches/`](patches/)

---

## Why This Exists for Cortensor & OpenMinion Builders

Builders shipping agents on OpenMinion 0.1.x + Cortensor Portal/Router routinely run into silent configuration and SDK traps:
- Pure read `@tool` functions missing `min_scope="READ_ONLY", idempotent=True` (triggering unexpected policy pauses) or containing `min_scope` typos (`OM001`, `OM002`).
- `forced_tools` typos silently dropped at runtime (`OM003`) or `subagent()` silently dropping a non-default `parent.agent_id` (`OM004`).
- `Handoff` targets with whitespace-only `instructions`/`name` crashing with `IndexError` (`OM005`).
- Committed API keys (`OM006`), broad `action_policy.mode="bypass"` (`OM007`), machine-specific absolute `storage.path` (`OM008`), setup preset IDs like `"cortensor-portal"` placed directly in `agents.<id>.provider` (`OM009`), or Cortensor Router `empty_result_max_attempts <= 0` / low timeouts (`OM010`).

`MinionAudit` catches all 12 rules (`OM001`–`OM012`) deterministically via `@tool` AST/config inspection first, then uses OpenMinion's agent runtime for prioritized remediation synthesis, bounded subagent verification, session follow-ups, and approval-gated report persistence.

---

## Quick Start

### 1. Install in an isolated Python 3.11+ virtual environment

```bash
git clone https://github.com/boowenchen/minion-audit.git
cd minion-audit
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

### 2. Run offline verification immediately (zero API keys required)

```bash
# Run all 15 unit, OpenMinion SDK integration, and bug-reproduction tests
pytest -v

# Scan the bundled flawed Cortensor/OpenMinion fixture repo
minion-audit scan examples/sample_agent_repo

# Run the OpenMinion 0.1.26 building-block & bug verification harness
minion-audit probe
```

### 3. Run a real model-backed OpenMinion audit

Generate a portable, secret-free `agents.json` for your preferred provider (`cortensor-portal`, `cortensor-router`, `openrouter`, `openai`, `gemini`, `ollama`, or `echo`):

```bash
# Example A: Cortensor Portal
minion-audit init-config --provider cortensor-portal --model oss-20b --out agents.local.json
export CORTENSOR_API_KEY="your-portal-key"

# Example B: OpenRouter (tested live with google/gemma-4-31b-it and openai/gpt-4.1-mini)
minion-audit init-config --provider openrouter --model google/gemma-4-31b-it --out agents.local.json
export OPENROUTER_API_KEY="your-openrouter-key"
```

Run the full multi-stage OpenMinion workflow:

```bash
# Policy DENY gate (default: approval_callback blocks write_audit_report)
minion-audit audit examples/sample_agent_repo \
  --config agents.local.json \
  --agent auditor \
  --report audit_denied.md

# Full ALLOW workflow (subagent cross-check + resume follow-up + approved report + MemoryBundle)
minion-audit audit examples/sample_agent_repo \
  --config agents.local.json \
  --agent auditor \
  --verify-subagent \
  --report audit_approved.md \
  --approve-write \
  --follow-up "Which single finding should be fixed first before deploying to Cortensor Portal?" \
  --export-memory audit_memory.json
```

---

## OpenMinion 0.1.26 Building Blocks Exercised

- **`APIRuntime`**: Shared application-owned runtime lifecycle, isolated `OPENMINION_HOME`/`OPENMINION_DATA_ROOT`, `runtime_posture()`, and `tool_inventory_report()`.
- **`@tool` Risk Classification**: `READ_ONLY` + `idempotent=True` evidence tools vs. `WRITE_SAFE` + `idempotent=False` `write_audit_report`.
- **`forced_tools` + `run_stream(on_delta=...)`**: Guaranteed evidence gathering before reasoning, with live streaming progress.
- **Structured `output_type` (`AuditVerdict`, `VerifierAssessment`)**: Pydantic v2 validation + recovery guard against OpenMinion's multi-JSON prose bug.
- **`subagent()` Delegation**: Bounded read-only `policy-verifier` cross-checking findings (with explicit workaround for upstream `#949`).
- **Policy Gate (`approval_callback`)**: Verified live on both `ALLOW` and `DENY` paths.
- **Sessions & Portable Memory**: Multi-turn follow-up (`session_id` / `thread_id` / `resume=True`) and `MemoryBundle` JSON export.

---

## Verified SDK Patches Included (`patches/`)

All three patches were tested with `git apply --check` against `openminion/openminion` `main` (`737d479`):

1. [`patches/0001-fix-handoff-whitespace-resolution.patch`](patches/0001-fix-handoff-whitespace-resolution.patch) — Fixes `IndexError` in `Handoff.resolved_description()` on whitespace-only `target.instructions` and empty returns on whitespace-only `Handoff.name`/`description`.
2. [`patches/0002-fix-agent-json-object-recovery.patch`](patches/0002-fix-agent-json-object-recovery.patch) — Iterates all candidate `{...}` JSON object spans in `Agent._coerce_output()` instead of failing on the first non-matching diagnostic JSON snippet.
3. [`patches/0003-fix-cortensor-empty-attempts-guard.patch`](patches/0003-fix-cortensor-empty-attempts-guard.patch) — Guards `CortensorProvider.complete()` against `empty_result_max_attempts <= 0` (`AssertionError`) and negative backoff (`ValueError`).

---

## Repository Layout

```text
minion-audit/
├── src/minion_audit/
│   ├── agent_runner.py     # Multi-stage OpenMinion 0.1.26 SDK orchestrator
│   ├── cli.py              # Rich CLI (scan, audit, probe, init-config)
│   ├── configs.py          # Secret-free portable agents.json generator
│   ├── models.py           # Pydantic v2 schemas (ScanReport, AuditVerdict, etc.)
│   ├── probe.py            # Automated OpenMinion 0.1.26 building-block probe
│   ├── scanner.py          # 12-rule AST & Cortensor config auditor (OM001..OM012)
│   └── tools.py            # Scoped READ_ONLY & WRITE_SAFE OpenMinion @tools
├── tests/
│   ├── test_scanner.py
│   ├── test_sdk_integration.py
│   └── test_sdk_findings.py
├── examples/sample_agent_repo/   # Realistic intentionally flawed Cortensor/OpenMinion repo
├── patches/                      # 3 git-apply-verified patches for openminion/openminion
├── docs/SDK_WORKFLOW.md
├── BUILDING_BLOCKS_TESTED.md
├── WHAT_WE_LEARNED.md
├── SDK_FEEDBACK_AND_TESTS.md
├── PROJECTS.yml
├── pyproject.toml
└── LICENSE
```

## License

MIT License — see [`LICENSE`](LICENSE). All sample credentials inside `examples/sample_agent_repo/` are synthetic non-functional test strings.
