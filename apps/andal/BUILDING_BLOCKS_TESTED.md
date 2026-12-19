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

## Cortensor Portal

Cortensor Portal (`api.cortensor.app/v1`, free plan) is exercised through the `portal/oss-20b`, `portal/gemma4` and `portal/qwen` aliases.

| Building block | How we tested it | Result |
|---|---|---|
| Portal chat completions with native tools | Full bench through the gateway, 900 s turns (`evidence/portal-oss-20b-t900/`) | Calls delivered as HTTP 200: 6/24 raw → 13/16 andal. Tasks 0/4 on both arms (turn timeouts, Portal latency) |
| Portal server-side tool validation | Observed 502 `model_tool_contract_violation` in three variants | Repaired live by `forced_tool_emulated`. Taxonomy in `PORTAL_FEEDBACK.md` |
| Multiple Portal models as failover targets | `portal/oss-20b → qwen → gemma4` on upstream errors, hedging on slow calls | Live failover chain recorded and replayed byte-identical in CI (`evidence/portal-v2/`) |
| Portal models as independent validators (`approval_callback`) | `examples/trust_gate_live.py`: oss-20b + qwen + gemma4 vote on 12 refund calls with known right answers | Panel 9/12 correct; 1 false allow (negative amount), 0 with a deterministic check in front. `evidence/trust-gate/` |

## Other OpenMinion building blocks checked statically

`andal lint` checks `@tool(min_scope=)` values, dangerous tools without an `approval_callback`, forced tools that are never offered, and `output_type` schemas whose fields never reach the model. It was run on 30 other Hackathon #5 projects in three passes (27 findings, 22 true; parsed only, never run); see `evidence/lint-field/REPORT.md`.
