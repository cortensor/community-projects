# OpenMinion 0.1.25 Building Blocks Tested

Every building block below was exercised directly against `openminion==0.1.25` with a real local Ollama backend (`qwen2.5:0.5b` and `qwen2.5:1.5b`) on Linux x86_64 (Python 3.12.16).

| OpenMinion Building Block | Where Used | Test Outcome | Notes |
| --- | --- | --- | --- |
| `openminion setup --provider ollama --model ... --no-chat` | CLI setup | **Pass** | Wrote `/home/ubuntu/.openminion/agents.json`; note `--json` fails without `--list-providers` (see `SDK_FIELD_REPORT.md`). |
| `openminion run "..."` | Smoke test | **Pass** | Verified end-to-end turn with local Ollama (`openminion: OPENMINION_READY`). |
| `openminion doctor --check-turn --json` | Diagnostics | **Partial / Rough Edge** | Runs turn check, but prints 45+ `INFO` bootstrap log lines before JSON output. |
| `@tool(min_scope="READ_ONLY", idempotent=True)` | `scan_env_hygiene`, `plan_env_remediation` | **Pass** | Clean registration and JSON string tool return. |
| `@tool(min_scope="WRITE_SAFE", dangerous=True, idempotent=False)` | `apply_env_remediation` | **Pass** (after scope fix) | Invalid `min_scope` string is not validated at decoration time (see Finding #1 in `SDK_FIELD_REPORT.md`). |
| `Agent(..., forced_tools=[...])` | `run_envlock_audit` | **Pass on `qwen2.5:1.5b`** | Reliably triggered `apply_env_remediation` on `qwen2.5:1.5b`; `qwen2.5:0.5b` failed to emit valid tool calls consistently. |
| `agent.run(..., approval_callback=...)` | Deny & Apply runs | **Pass** | Exact `(tool_name, args, approval_id) -> bool` callback enforced both deny (`Confirmation denied. The action was not run.`) and approve paths on disk. |
| `session_id` reuse & isolation | `--check-sessions` | **Pass** | Verified separate `session_id` vs `<session_id>-isolated` dispatch on SQLite session storage. |
| `TurnTimeoutError` / `ProviderError` | `run_envlock_audit` | **Pass** | Caught `TurnTimeoutError` cleanly during 90s CPU inference test and recorded it in JSON evidence without crashing CLI. |
