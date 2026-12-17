# Building Blocks Tested
- Agent + session_id: one isolated session for the brief.
- @tool READ_ONLY idempotent check_request: deterministic facts, model cannot invent score.
- @tool dangerous=True save_report + approval_callback: write only after human yes; deny path writes nothing (verified in offline gate, to re-verify in model demo).
- ProviderError / TurnTimeoutError: caught, falls back to deterministic brief.
- Not yet tested: live Cortensor Portal model run (no Portal access confirmed), memory, subagents, MCP.
- Live model run 2026-12-17: openminion 0.1.27, Ollama qwen2.5:0.5b local. check_request tool invoked; finance guardrail and 90s timeout fallback both observed and handled. forced_tools=["check_request"] added.
