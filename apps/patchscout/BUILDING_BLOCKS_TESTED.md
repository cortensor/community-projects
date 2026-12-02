# OpenMinion `0.1.24` Building Blocks Tested — PatchScout

PatchScout exercises **8 core OpenMinion `0.1.24` SDK building blocks** inside a single reproducible pre-merge PR risk triage workflow (`python -m patchscout analyze`). Every row below reflects real model-backed execution against `examples/agents.openai.json` (`openai` / `gpt-4.1-mini`) and cross-provider comparison against `examples/agents.gemini.json` (`gemini` / `gemini-flash-lite-latest`), plus deterministic unit tests (`pytest -v`).

## Scorecard (8/8 Building Blocks Exercised)

| # | Building Block | OpenMinion Surface | Where Used in PatchScout | Live Result | Verification & Evidence |
| --- | --- | --- | --- | --- | --- |
| 1 | **Application-Owned Runtime** | `APIRuntime.from_config_path()` & `runtime.close()` | `patchscout/workflow.py` (`run_patchscout_workflow`) | **PASS** | Shared a single `APIRuntime` across 5 distinct `Agent` context managers with deterministic SQLite/lifecycle teardown (`runtime.manager.shutdown`). |
| 2 | **Least-Privilege Read-Only Tools** | `@tool(min_scope="READ_ONLY", idempotent=True, tags=...)` | `patchscout/tools.py` (`inspect_git_diff`, `scan_hazard_patterns`, `check_test_pairing`) | **PASS** | All 3 tools registered dynamically per run, executed with `0` tool errors and zero source mutations, and audited into `tool_invocations[]`. |
| 3 | **Deterministic Tool Enforcement** | `Agent(tools=[...], forced_tools=[...])` | `patchscout/workflow.py` (Stage 1: `patchscout_scanner`) | **PASS** | Guaranteed `3/3` audit tools executed before synthesis (`tool_calls=3`, `tool_errors=0`) on both OpenAI `gpt-4.1-mini` and Gemini `gemini-flash-lite-latest`. |
| 4 | **Structured Pydantic v2 Output** | `Agent(output_type=TriageReport)` & `AgentOutputValidationError` | `patchscout/schemas.py` & `patchscout/workflow.py` (Stage 2: `patchscout_verdict`) | **PASS (with explicit schema instructions)** | Validated strict `TriageReport` JSON (`decision="BLOCK"`, `risk_score`, `findings[]`, `required_checks[]`). Surfaced SDK Finding #1 (`output_type` validates post-hoc without auto-injecting JSON schema). |
| 5 | **Durable Sessions & Isolation** | `session_id`, explicit `thread_id`, SQLite session store | `patchscout/workflow.py` (Stage 3: `patchscout_memory_check`) | **TESTED (SDK Finding #2 & #3)** | Confirmed `session_history_available=true` + `thread_decision_action="resume_thread"` when passing `thread_id`, and `isolated_history_available=false` + zero cross-session bleed on isolated control session. Surfaced reproducible `openminion==0.1.24` multi-turn `task_entry` quote-validation regression. |
| 6 | **Human-in-the-Loop Peer Handoff** | `Handoff(target=writer)` + `approval_callback(tool_name, args, approval_id)` | `patchscout/workflow.py` (Stage 4: `triage_coordinator` -> `remediation_writer`) | **PASS** | Pass 1 (`allow_once=False`) denied `transfer_to_remediation_writer` before `remediation_writer` ran (`respond_kind="policy_confirmation_prompt"`). Pass 2 (`allow_once=True`) granted a single-use approval token and enforced `"allowance spent"` on any repeat attempt. |
| 7 | **Bounded Subagent Delegation** | `subagent(parent, name=..., timeout_seconds=90)` | `patchscout/workflow.py` (Stage 5: `release_lead` -> `release_reviewer`) | **PASS** | Produced a concise 2-sentence executive merge recommendation under a strict 90-second timeout budget. |
| 8 | **Capability Matrix & Doctor Diagnostics** | `provider_capability_matrix(LLMCatalogConfig)` & `openminion doctor --check-turn` | `patchscout/workflow.py` (`inspect_capabilities`) & CLI smoke verification | **PASS** | `doctor --check-turn` passed `24 ok / 3 warn / 0 fail` on both OpenAI and Gemini; `provider_capability_matrix()` emitted structured capability rows for `active-openai`, `cortensor-portal`, and `local-ollama`. |

---

## Automated Unit Verification (`pytest -v`)

Three offline deterministic tests in `tests/test_patchscout.py` verify the non-LLM logic independently of network access:

1. `test_demo_fixture_and_readonly_tools` — generates the 2-commit risky PR fixture repo and verifies `inspect_git_diff`, `scan_hazard_patterns` (4 hazards), and `check_test_pairing` (`src/billing_sync.py` unpaired).
2. `test_triage_report_pydantic_validation` — verifies `TriageReport` accepts valid `BLOCK` payloads and rejects out-of-range `risk_score` values.
3. `test_operator_approval_callback_deny_and_allow_once` — verifies `make_operator_callback` denies all calls when `allow_once=False`, allows exactly one `transfer_to_remediation_writer` call when `allow_once=True`, rejects unexpected tool names, and rejects second reuse with `"allowance spent"`.

---

## Reproducible Live Trace Artifacts

- Primary live trace (OpenAI `gpt-4.1-mini`): [`examples/live-run/run-trace.json`](examples/live-run/run-trace.json)
- Human-readable Markdown report: [`examples/live-run/report.md`](examples/live-run/report.md)
- Detailed SDK findings & reproduction logs: [`WHAT_WE_LEARNED.md`](WHAT_WE_LEARNED.md)
