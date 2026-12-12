# Runbook Sentinel (`openminion==0.1.26`)

A DevOps **Git, CI Failure Triage, and Runbook Verification** agent built on the **OpenMinion 0.1 Python SDK** for **Cortensor Hackathon #5**.

Runbook Sentinel inspects a target repository, its CI failure logs, its Markdown runbooks/README, and its `.openminion/agents.json` config using path-confined read-only tools, enforces evidence-ledger grounding against hallucinated commits/env vars, validates findings with an independent verifier `subagent`, and blocks disk writes behind an operator `approval_callback` gate.

---

## Problem It Solves

Builder teams using decentralized inference nodes (Cortensor Portal/Router) or hosted/local LLMs hit four recurring DevOps failures before and during shipping:

1. **Broken quickstart commands & env drift:** `README.md` references scripts that were renamed/deleted, or code reads `os.getenv(...)` keys missing from `.env.example`.
2. **Silent OpenMinion configuration traps:** Setting `"model"` under `agents.<id>` instead of `providers.<id>.model` (ignored by `0.1.26`, `#1075`), naming `"default"` with a mismatched display `"name"` (`UnknownProfileError`), or leaving Cortensor `timeout_seconds` at default `60s` when single turns execute 10+ internal Brain HTTP calls.
3. **Noisy CI failures + accidental secret exposure in logs:** Unparsed pytest tracebacks, `HTTP 401/413/429/502` gateway errors, and raw bearer/API tokens pasted in CI output.
4. **Ungrounded agent summaries:** LLMs fabricating commit SHAs, file paths, or environment variables not present in tool output.

Runbook Sentinel separates deterministic fact extraction from LLM synthesis and forces every claim through an SHA-256 `EvidenceLedger`, a read-only verifier `subagent`, and a human approval gate (`@tool(dangerous=True)` + `action_policy`).

---

## OpenMinion 0.1 SDK Workflow

See [docs/SDK_WORKFLOW.md](docs/SDK_WORKFLOW.md) for the full diagram. At runtime:

1. **Application SQLite Boundary (`AuditStore`):** Tracks `request_id` -> OpenMinion `session_id` / `run_id` / `result_id`, rejecting conflicting `request_id` reuse.
2. **Primary Triage Agent (`APIRuntime` + `Agent`):** Executes 4 path-confined `@tool(min_scope="READ_ONLY", idempotent=True)` checks:
   - `inspect_git_history` (branch, HEAD, recent commits, risky commit messages, untracked/modified `.env`)
   - `triage_ci_log` (pytest failures, Python tracebacks, HTTP `401–504` / `ProviderError`s, and redacted token-pattern alerts without leaking raw secrets)
   - `verify_runbook_commands` (fenced bash/shell script paths + `os.getenv` vs `.env.example`)
   - `probe_openminion_config` (checks `.openminion/agents.json` for `agents.<id>.model` trap, Cortensor `<420s` timeouts, inline keys, and `auth_env_unset`)
3. **Evidence Grounding & Self-Correction:** Compares `TriageReport` claims against `EvidenceLedger` SHA-256 entries. Rejects unobserved commit SHAs, env vars, or unknown `evidence_ref`s, triggers 1 correction turn in the same `session_id`, and falls back deterministically from the ledger if needed.
4. **Verifier Subagent (`openminion.subagent`):** Spawns a bounded child agent with `verify_ledger_claims` to audit recorded evidence before report persistence.
5. **Operator Approval Gate (`approval_callback` + `action_policy`):** `write_remediation_report` is marked `@tool(dangerous=True)` and paired with `action_policy` (`enforce_safe` + `ask`). Denying leaves disk untouched; approving writes `remediation_report.md` and `triage_summary.json`.
6. **Streaming Follow-up & Portable Memory:** Calls `APIRuntime.submit_turn` -> `handle.stream()` to collect live `TurnChunk` events and exports an `incident_memory_bundle.json` (`MemoryBundle` `v1`) validated with `import_bundle(..., trust_mode="candidate")`.

---

## Setup & Quickstart

### 1. Create a Python 3.11 environment and install dependencies

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

### 2. Run the 1-command end-to-end terminal demo (offline wire mode)

Runs an in-process OpenAI-compatible HTTP server (`LocalWireMockServer`) exercised by real OpenMinion `APIRuntime` HTTP transport:

```bash
python run_demo.py
```

The demo executes:
- **Stage A:** Approval Gate **DENY** check (`write_remediation_report` blocked, `remediation_report.md` not created)
- **Stage B:** One-shot ungrounded draft injection (`deadbeef99` / `FAKE_UNOBSERVED_VAR` / `ev-999-missing`) -> caught & recovered -> `evidence_verifier` subagent -> operator **ALLOW** -> `remediation_report.md`, `triage_summary.json`, `submit_turn` stream chunks, and `incident_memory_bundle.json`.

### 3. Run against a real provider (`--live` or CLI)

Copy `.env.example` to `.env`, set credentials (`CORTENSOR_API_KEY`, `GEMINI_API_KEY`, `OPENAI_API_KEY`, `OPENROUTER_API_KEY`, `GROQ_API_KEY`, or a local `ollama` / `cortensor-router` endpoint), and choose a preset (`cortensor-portal`, `cortensor-router`, `gemini`, `openai`, `openrouter`, `groq`, `ollama`, `echo`):

```bash
# Inspect an agents.json for Cortensor/OpenMinion traps
runbook-sentinel verify-config --config <agents-config-path>

# Offline deterministic fallback smoke using OpenMinion's built-in echo provider
runbook-sentinel triage --repo . --provider echo --yes

# Live demo run against Cortensor Portal (requires CORTENSOR_API_KEY + RUNBOOK_SENTINEL_MODEL)
python run_demo.py --live --provider cortensor-portal
```

Configuration environment variables recognized by CLI / presets (and listed in `.env.example`):
- `RUNBOOK_SENTINEL_PROVIDER`, `RUNBOOK_SENTINEL_MODEL`, `RUNBOOK_SENTINEL_DB`
- `CORTENSOR_API_KEY`, `CORTENSOR_API_URL`, `CORTENSOR_SESSION_ID`, `CORTENSOR_ENDPOINT`
- `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `GROQ_API_KEY`
- `OPENMINION_CONFIG`, `OPENMINION_LIVE_CONFIG`

### 4. Run the test suite

```bash
pytest -m "not live" -v
```

Opt-in live smoke test when credentials are available:

```bash
OPENMINION_LIVE_CONFIG=<path-to-agents.json> pytest -m live -v
```

---

## Building Blocks Tested

Honest summary (full matrix in [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md)):

- **Tested via offline OpenMinion HTTP wire server & `echo` provider (`21` passing pytest tests):** `APIRuntime.from_config_path`, `Agent`, `Agent.run`, `@tool(min_scope="READ_ONLY")`, `@tool(dangerous=True)`, `action_policy` (`enforce_safe` + `ask`), `approval_callback` (allow vs deny), `forced_tools`, `openminion.subagent`, multi-turn `session_id` grounding recovery, `APIRuntime.submit_turn` + `handle.stream()`, `MemoryBundle` export/save/load/import, and all 8 `config_presets` shapes.
- **Not tested live in build environment:** Real remote inference on Cortensor Portal, Cortensor Router node, Gemini, OpenAI, OpenRouter, Groq, or local Ollama (no API keys or running Ollama server present locally). Those paths are gated under `--live` / `@pytest.mark.live`.
- **Bonus SDK bug hunt:** Discovered, reproduced with red/green pytest tests, and patched an unreported optional/aliased container argument repair bug in `openminion==0.1.26` (`argument_repair.py`). See `BUG_REPORT.md` and `sdk_bugfix_patch.diff` in the parent workspace.

---

## What We Learned

Concrete engineering notes in [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md):

1. **Optional container `@tool` args fail JSON-string coercion:** `_structured_schema_field()` in `argument_repair.py` misses Pydantic v2 `anyOf`/`oneOf`/`allOf` (`list[str] | None`, `dict[str, str] | None`, `BaseModel | None`).
2. **Brain's trajectory redactor masks safe tool keys containing `secret` or `credential`:** Replaced `list`/`bool` fields in `outputs.data` with the string `"[REDACTED]"` before final synthesis.
3. **`agents.default.name` vs profile key causes `UnknownProfileError`:** Fixed by omitting `"name"` on `agents.default` and passing `agent_id="default"`.
4. **High internal Brain call multiplier (`14` HTTP calls for `4` tools):** Reinforces why Cortensor presets require `timeout_seconds >= 420` (with zero automatic retries on `cortensor` / `cortensor_portal`).
5. **`Agent(output_type=Model)` does client-side validation only** and console channels can prepend speaker prefixes (`"AgentName: ..."`), both handled explicitly in `grounding.py`.

---

## License

MIT — see [LICENSE](LICENSE).
