# What We Learned Building DryUndo on OpenMinion 0.1.27

1. **Deterministic proof must stay outside the LLM.** SQLite copy, row-loss diff, logical SHA-256 checksum, and file-byte SHA-256 verification belong in pure Python (`dryundo/engine.py`), while OpenMinion orchestrates tools, session rules, and the human approval gate.
2. **Echo mode is a plumbing check, not a tool-calling simulator.** On `echo`, `forced_tools` never executes the Python function and `output_type` always fails validation. Testing against a real live provider (OpenRouter) proved real `@tool` execution and exposed `result.metadata["model"] == "brain-orchestrator"`.
3. **Provider preset drift hurts first-run DX.** `config init --provider groq` still defaults to `llama-3.3-70b-versatile` (HTTP 404 on Groq), and `setup --list-providers` advertises `cortensor-portal` while runtime `SUPPORTED_PROVIDERS` only accepts `cortensor`.
4. **Strict session pinning is a feature once you know it.** Prefixing `session_id` with the active provider prevents cross-profile session collisions.
5. **Cortensor builder relevance.** Node/router operators maintain local SQLite state (miners, sessions, tasks). DryUndo's `fixtures/cortensor.db` scenario demonstrates catching a destructive `ALTER TABLE sessions DROP COLUMN state` migration (40 rows affected, `MISMATCH`) before touching live node state.
