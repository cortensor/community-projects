# Building Blocks Tested — OpenMinion 0.1.26 SDK

Environment: `openminion==0.1.26`, Python 3.11 (Linux x86_64), OpenAI-compatible provider (`gemini-3.1-flash-lite`), local SQLite storage. Cortensor Portal was not tested (no Portal credentials available during the run); Cortensor `/status` probing is implemented in `minion-qa probe` and unit-tested.

## Summary Matrix

| OpenMinion 0.1.26 Building Block | How MinionQA Exercised It | Status | Notes |
|---|---|---|---|
| `openminion.Agent` + `output_type=QAReport` | High-level typed audit (`--runtime agent`) returning Pydantic `QAReport` | Worked with caveats | Breaks if model prose contains an earlier JSON object or `respond` tool envelope — fixed upstream in [openminion/openminion#1169](https://github.com/openminion/openminion/pull/1169) ([#1168](https://github.com/openminion/openminion/issues/1168)). |
| `Agent(..., forced_tools=[...])` | Forces `qa_collect_evidence` before final verdict | Worked | Reliably invoked on every run; compact payload avoids judge budget overflow. |
| `Agent.run_stream()` | Live CLI `--stream` progress deltas | Worked | Streams status/tool/final chunks cleanly. |
| `APIRuntime.from_config_path()` + `submit_turn()` | Low-level runtime mode (`--runtime api`) with `try/finally runtime.close()` | Worked | Emits deterministic `session_id`, `trace_id`, `run_id`, and 37 typed `TurnChunk` events in verified run `qa-c44fec2036be`. |
| `handle.stream()` + `handle.resolve_approval()` | Interactive policy gate for `qa_execute_tests` (`--run-tests --approve-exec`) | Worked with caveats | Must filter `chunk.kind == "approval" and chunk.data.get("phase") == "requested"`; `resolve_approval(decision="allow_once")` unblocked `qa_execute_tests` (`approval#21 -> tool_completed#24`). |
| `@tool(min_scope="READ_ONLY", idempotent=True)` | `qa_collect_evidence`, `qa_inspect_manifest`, `qa_scan_secrets`, `qa_probe_provider`, `qa_compare_history` | Worked | Executes without approval prompt when `allow_read_only_without_prompt: true`. Stamping UTC `observed_at` satisfies the freshness verifier. |
| `@tool(idempotent=True)` (default `WRITE_SAFE`) vs `min_scope="POWER_USER"` | Approval-gated `qa_execute_tests` | Mixed | `min_scope="POWER_USER"` still fails after `allow_once` (`tool.execute.elevated` denied); default `WRITE_SAFE` works cleanly with `allow_once` / `deny`. |
| `runtime.tools.temporary_registration_scope()` | Registering custom `@tool` families with `APIRuntime` | Did not work across `submit_turn()` | Holding the lock across `submit_turn()` + `handle.stream()` deadlocks the background turn worker in `run.queued`. Workaround: `build_registrar(family).register(runtime.tools)` with `finally` cleanup. |
| `closure_gate` (`judge`) + `override_system_prompt` | Passing `Agent(instructions="... Return ONLY raw JSON ...")` | Did not work | Triggers `brain.closure_gate.invalid_structured_output` and `brain.fail_closed.judge_invalid_output` ([#1170](https://github.com/openminion/openminion/issues/1170)). Over-1200-token tool outputs also drop `toolsum` segments from judge context. |
| Sessions & Telemetry IDs | Correlating `request_id` with `session_id`, `trace_id`, `run_id` in `.minion_qa_state/ledger.db` | Worked | Enabled verified cross-run regression deltas (`FAIL 90/100` -> `SHIP 100/100`, `+10 points`). |
| Diagnostics & `agents.json` Config | Zero-token `minion-qa probe` + secret hygiene check for inline `api_key` | Worked | Catches misconfigured endpoints and accidental plaintext keys before spending inference tokens. |

## Verified Model-Backed Runs

1. **Regression catch (`qa-0f16154c51bb`, `api_runtime`)**: `FAIL (90/100)` — `qa_execute_tests` approved via `ActionPolicy`, caught a real test assertion bug in `test_manifest_and_secret_hygiene`.
2. **High-level `Agent` pass (`qa-14c0778b9b11`, `agent`)**: `SHIP (100/100)` — `regression_delta: "+10 points vs FAIL (90/100)"`, `session_id=minion-qa-325244e0`, `trace_id=00eb4d6ec56848368b523502109db99b`.
3. **Low-level `APIRuntime` pass (`qa-c44fec2036be`, `api_runtime`)**: `SHIP (100/100)` — 37 `TurnChunk` events, interactive `allow_once` approval on `qa_execute_tests` (`approval_id=91c6e3e23aaf4573aed1cd1aa5afb0c6`), `session_id=minion-qa-api-1862e6ba`, `trace_id=8166904a4b4245a59bd6256e28c9f1d4`.
