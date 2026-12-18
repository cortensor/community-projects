# Building blocks tested

OpenMinion 0.1.27. Models: gpt-oss-20b, reached through OpenRouter, then the Andal gateway. Evidence is in `evidence/pilot-gpt-oss-20b/` (results and the full per-call ledger).

| Building block | How we tested it | Result (raw arm → andal arm, pilot N=1) |
|---|---|---|
| `Agent.run` + single `@tool(min_scope="READ_ONLY", idempotent=True)` | `tool_single`: order lookup | pass → pass |
| Multi-step tool chaining | `tool_chain`: `find_customer` then `list_orders` | pass → fail. The closure judge sent null `memory_use_refs`, a repair now exists (`tool_args_schema_conformed`) |
| Typed tool args (int, bool, list[str]) | `typed_args`: `schedule_reminder(45, True, ["email","sms"])` | pass → pass |
| `output_type=` pydantic validation | `structured`: invoice extraction | pass → pass. In a smoke run before the task_update repair, it failed with the canned "restate the current task" (openminion#719) |
| `@tool(dangerous=True)` + `approval_callback` | `approval`: `archive_ticket` must ask, then run | pass → pass, with `min_scope="WRITE_SAFE"`. An invalid scope such as `"WORKSPACE_WRITE"` crashed the turn after approval (see WHAT_WE_LEARNED) |
| `subagent(parent, ...)` | `subagent`: arithmetic delegated to a child | pass → pass |
| Plain long-form answer | `long_answer`: at least 150 words | provider_error (HTTP 402, our credit) → pass |
| `ProviderError` / `TurnTimeoutError` / `AgentOutputValidationError` | Classified as bench outcomes | Observed: `ProviderError` with HTTP 402 surfaced cleanly |
| `agents.json` provider config | `andal setup` writes the per-agent `provider_config_overrides` and `model_connections` | Works only when the connection id equals the provider name (`openai`). Otherwise the model silently falls back to `providers.openai.model` |

Cortensor Portal (`api.cortensor.app/v1`, free plan) is exercised through the `portal/oss-20b`, `portal/gemma4` and `portal/qwen` aliases. Results are in `evidence/portal/`.
