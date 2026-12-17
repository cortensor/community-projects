# Building Blocks Tested
- Agent + session_id: one isolated session for the brief.
- @tool READ_ONLY idempotent check_request: deterministic facts, model cannot invent score.
- @tool dangerous=True save_report + approval_callback: write only after human yes; deny path writes nothing (verified in offline gate, to re-verify in model demo).
- ProviderError / TurnTimeoutError: caught, falls back to deterministic brief.
- Not yet tested: live Cortensor Portal model run (no Portal access confirmed), memory, subagents, MCP.
