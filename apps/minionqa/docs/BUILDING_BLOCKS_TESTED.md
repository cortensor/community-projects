# Building Blocks Tested — MinionQA

OpenMinion 0.1.26, exercised through MinionQA's own runs:

- **Agent execution** — `Agent(instructions, tools, session_id).run(prompt)`
  returning `AgentRunResult` with `text`, `session_id`, `run_id`,
  `thread_id`, and rich `metadata` (`tool_calls_count`, `tool_errors`,
  `llm_call_counts_by_purpose`, `brain_status`). The metadata made
  per-case diagnostics in reports essentially free.
- **Tools** — `@tool(min_scope="READ_ONLY", idempotent=True)` on plain
  functions (arithmetic, fixture price lookup, discount, word counting).
  Recording calls inside the tool body gives an exact trajectory
  (name, args, result) without SDK hooks.
- **Sessions** — one `session_id` per case for isolation; session ids are
  recorded in every report for traceability.
- **Providers** — `echo` for credential-free bring-up, `ollama` for real
  local trajectories, provider switching via `agents.json`
  (`agents.openminion.provider`, per-provider `model`,
  `tool_call_strategy`, `timeout_seconds`).
- **Diagnostics** — `openminion doctor --check-turn --json` (26 checks,
  exit 0 on our setup) and run metadata as the evidence surface.
- **Config** — `openminion config init --provider <name>` bootstrap plus
  programmatic patching of `agents.json`.
