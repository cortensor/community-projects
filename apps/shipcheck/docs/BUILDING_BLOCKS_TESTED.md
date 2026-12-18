# Building Blocks Tested

- Tools: `@tool(min_scope="READ_ONLY", idempotent=True)`, `tools=[...]`,
  `forced_tools=[...]` — model must call both tools before answering.
- Sessions: explicit `session_id="shipcheck-demo"`.
- Errors: `ProviderError` / `TurnTimeoutError` at the boundary.
- Timeout: per-run `timeout_seconds=120`.
- Cleanup: `Agent` as context manager.
- Provider discovery: `openminion setup --list-providers --json`.
- Wiring check: `openminion config init --provider echo --force` +
  `openminion run "hello"` (echo is wiring proof only, labeled as such).
