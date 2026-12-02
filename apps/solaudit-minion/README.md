# SolAuditMinion

**Smart Contract Security Pre-Triage & Invariant Verification Agent built natively on `openminion==0.1.24`** for **Cortensor Hackathon #5**.

- **Standalone Repository:** https://github.com/ngominhtam1998/solaudit-minion
- **2-Minute 1080p Broadcast Demo Video:** [Watch via GitHub Pages Player](https://ngominhtam1998.github.io/solaudit-minion/) · [Direct Release MP4 (`v0.1.0`)](https://github.com/ngominhtam1998/solaudit-minion/releases/download/v0.1.0/solaudit_minion_demo_1080p.mp4)
- **Verification Snapshot:** `pytest -v` (**14/14 PASSED**), `openminion doctor` (**OK — `ok=20 fail=0 critical=0`**), fresh `$0` live OpenRouter receipt (`examples/live_openrouter/`), and deterministic offline `v1 -> v2` Remediation Delta (`examples/offline_demo/`).

SolAuditMinion reviews Solidity smart contracts (and revision diffs) through a bounded, permission-gated OpenMinion agent pipeline, cross-checks every LLM finding against exact source lines and symbols (grounding guard), tracks cross-run remediation deltas via portable OpenMinion `MemoryBundle` snapshots, and writes evidence-linked Markdown audit reports + Foundry invariant test skeletons (`.t.sol`) behind a fail-closed, single-use OpenMinion `action_policy` approval gate.

---

## Why SolAuditMinion?

Web3 and Cortensor ecosystem builders ship staking vaults, reward escrows, and settlement contracts where subtle access-control, reentrancy, unchecked-ERC20, and precision-truncation bugs are fatal. Existing generic audit scripts either trust unverified LLM prose (hallucinated line numbers/functions) or grant unrestricted filesystem write access to the model.

SolAuditMinion enforces **least privilege and deterministic verification at every stage** using OpenMinion `0.1.24`'s core primitives:

1. **Stage 1 — Grounded Coordinator (`Agent` + `READ_ONLY` `@tool` + `forced_tools` + SQLite `session_id`)**
   - Auto-allowed read-only tools (`inspect_solidity_contract`, `diff_contract_revisions`, `read_contract_lines`) parse the target Solidity contract deterministically and extract functions, modifiers, state variables, and line-anchored static signals (`SOL-AC-01`, `SOL-REENT-01`, `SOL-TXORIGIN-01`, `SOL-RET-01`, `SOL-PREC-01`).
2. **Stage 2 — Bounded Specialist (`subagent()` + `output_type=AuditVerdict` Pydantic v2)**
   - Delegates vulnerability reasoning and Foundry invariant synthesis to an isolated child `subagent()` with bounded `timeout_seconds`, structured Pydantic v2 output validation (`AuditVerdict`), corrective retry on `AgentOutputValidationError`, and typed `ProviderError` / `TurnTimeoutError` handling.
3. **Stage 3 — Deterministic Grounding Guard**
   - Cross-checks every finding's `line_number` (`1..line_count`) and `function_name` against the real Solidity contract AST/index. Hallucinated line numbers or non-existent symbols are rejected rather than printed into the report.
4. **Stage 4 — Fail-Closed Single-Use Approval Gate (`action_policy` + `SolAuditApprovalGate`)**
   - Artifact persistence (`write_audit_artifacts`, `min_scope="WRITE_SAFE"`, `idempotent=False`) is gated by `approval_callback`.
   - Default policy matrix verifies **four invariants on every run**:
     1. `DENY` blocks writes (0 files created).
     2. `ALLOW_ONCE` writes the Markdown report and Foundry `.t.sol` skeleton once.
     3. Replay/duplicate write on the same gate is rejected (`denied:single_use_write_allowance_already_consumed`).
     4. Destructive in-place patching (`write_remediation_patch`, `dangerous=True`) is denied by default (`denied:destructive_source_mutation_blocked_by_default`).
5. **Stage 5 — Runtime Streaming (`APIRuntime.submit_turn()`)**
   - Exercises OpenMinion's typed `TurnChunk` stream (`handle.stream()` + `handle.result()`) for an executive deployment summary.
6. **Stage 6 — Portable Cross-Run Memory (`MemoryBundle` + Remediation Delta)**
   - Persists each revision's structured audit summary into an OpenMinion `MemoryBundle` (`export_bundle`, `save_bundle`, `load_bundle`, `import_bundle`). Running Run 2 on a patched contract produces a deterministic **Remediation Delta** (`FIXED`, `PERSISTING`, `NEW`).

---

## Quickstart (Zero API Key — 10-Second Reproducible Demo)

Requires **Python 3.11+**. Zero paid APIs required.

```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
```

### 1. Run the 1-Command `v1 -> v2` Remediation Delta Demo (Offline Local HTTP)

Runs the **full real `openminion==0.1.24` runtime stack** (`APIRuntime`, `Agent`, `subagent()`, `ToolRegistry`, `PolicyCtl`, `MemoryBundle`, `submit_turn()`) against an embedded loopback OpenAI-compatible HTTP server (`127.0.0.1`) with zero mocks and zero API keys:

```bash
python run_demo.py
```

Outputs are written to `runs/demo_output/run1_v1/` and `runs/demo_output/run2_v2_delta/`:
- `cortensorstakingvault_v1_audit_report.md` + `CortensorStakingVaultInvariant.t.sol` (`BLOCK_DEPLOY`, 7 grounded findings)
- `cortensorstakingvault_v2_fixed_audit_report.md` + `CortensorStakingVaultInvariant.t.sol` (`REVIEW_REQUIRED`, **4 FIXED, 1 PERSISTING, 0 NEW**)
- `*_receipt.json` (full verifiable run receipt with approval records & stream chunk telemetry)

### 2. Run Against a Real Model (Provider-Neutral)

SolAuditMinion writes an isolated, secret-free `agents.json` (using `api_key_env` only — never writing inline secrets to disk) and supports every major provider:

```bash
# OpenRouter free-tier models ($0 — set OPENROUTER_API_KEY in env)
python run_demo.py --provider openrouter --model nvidia/nemotron-3.5-lightning:free
python run_demo.py --provider openrouter --model nvidia/nemotron-3-ultra-550b-a55b:free
python run_demo.py --provider openrouter --model google/gemma-4-31b-it:free

# Cortensor Portal / Router (set CORTENSOR_API_KEY and optional CORTENSOR_API_URL)
python run_demo.py --provider cortensor --model gpt-oss-20b

# Local Ollama (requires `ollama serve` + `ollama pull qwen2.5:3b`)
python run_demo.py --provider ollama --model qwen2.5:3b

# Audit any single Solidity contract directly
python -m solaudit_minion.cli audit samples/CortensorStakingVault_v1.sol --provider offline
python -m solaudit_minion.cli diff samples/CortensorStakingVault_v1.sol samples/CortensorStakingVault_v2_fixed.sol
```

### 3. Run the Full Test Suite (`pytest`)

```bash
pytest -v
```

Includes **14 automated tests** across 4 modules (14/14 PASS):
- `tests/test_analyzer.py` — Solidity static detectors, revision diffing, grounding guard rejection of hallucinated lines/functions, Markdown/Foundry emitters.
- `tests/test_policy_and_memory.py` — Single-use fail-closed `SolAuditApprovalGate` & `MemoryBundle` v1→v2 delta tracking.
- `tests/test_e2e_openminion.py` — Full real `openminion==0.1.24` E2E v1→v2 workflow (zero mocks).
- `tests/test_openminion_bugs.py` — Minimal reproducible regression proofs for the **original OpenMinion 0.1.24 bugs** reported and fixed upstream.

---

## Upstream `openminion/openminion` Engineering Contributions

During this build we audited `openminion==0.1.24` and `openminion/openminion` `dev`, filed reproducible issues acknowledged and assigned to `@ngominhtam1998` by `@wireindevice`, submitted merge-ready fix PRs, and responsibly disclosed one policy-layer security advisory:

- **Issue [#917](https://github.com/openminion/openminion/issues/917) → PR [#920](https://github.com/openminion/openminion/pull/920)** (`CortensorProvider`): Fixes ignored `config["tool_call_strategy"]` in completion prompts, `AssertionError` crash on `empty_result_max_attempts <= 0`, and unreachable `EMPTY_PAYLOAD` `trace_id`/`attempts` exhaustion diagnostics (`150 passed + 36 subtests`; `CortensorProvider.complete` ratcheted `169 → 153` LOC).
- **Issue [#918](https://github.com/openminion/openminion/issues/918) → PR [#919](https://github.com/openminion/openminion/pull/919)** (`Agent.__init__`): Deduplicates identical `@tool` references and rejects `@tool`/`Handoff` name collisions early at construction (`129 passed`).
- **Private Security Advisory `GHSA-jm47-pq7f-v8f9`** (`PolicyCtl` grant expiry offset bypass): Responsibly reported privately under `openminion/openminion`'s `SECURITY.md` (exploit details intentionally withheld from public files).

---

## Hackathon #5 Documentation & Evidence

- **Live OpenRouter Execution Receipt (`nvidia/nemotron-3.5-lightning:free`, `$0`):** [examples/live_openrouter/run1_v1/cortensorstakingvault_v1_receipt.json](./examples/live_openrouter/run1_v1/cortensorstakingvault_v1_receipt.json) (`coordinator_run_state=completed`, `grounding.passed=true`, `DENY` / `ALLOW_ONCE` / `replay_blocked` verified with live tool-call IDs, `12` live `TurnChunk` stream events)
- **Deterministic Offline `v1 -> v2` Remediation Delta Outputs:** [examples/offline_demo/](./examples/offline_demo/) (`errors=[]`, `4 FIXED, 1 PERSISTING, 0 NEW`, all 4 policy matrix probes verified)
- **`openminion doctor` Verification Report:** [examples/openminion_doctor.txt](./examples/openminion_doctor.txt) (`doctor: OK (ok=20 warn=6 fail=0)`, `critical=0`, zero inline secrets)
- **Building Blocks Tested:** [BUILDING_BLOCKS_TESTED.md](./BUILDING_BLOCKS_TESTED.md)
- **What We Learned (Actionable Feedback + Free-Tier / Reasoning Model Notes):** [WHAT_WE_LEARNED.md](./WHAT_WE_LEARNED.md)
- **Original OpenMinion 0.1.24 Bug Reports & Upstream Fix PRs:** [FINDINGS.md](./FINDINGS.md)
- **Project Status & Changelog:** [STATUS.md](./STATUS.md) and [RELEASE.md](./RELEASE.md)

---

## External Dependencies & License

- **Runtime dependencies (`requirements.txt`):** `openminion==0.1.24`, `pydantic>=2.0` (bundled with OpenMinion), `pytest>=8.0` (tests). Zero external blockchain RPC keys or paid APIs required.
- **License:** [MIT](./LICENSE)
