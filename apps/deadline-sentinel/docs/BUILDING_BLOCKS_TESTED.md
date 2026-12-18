# Building Blocks Tested

- **Config / providers**: `config init --provider echo` works;
  `status readiness` honestly labels the state `demo`, not `ready`.
  `setup --list-providers` lists openai/anthropic/openrouter/ollama/
  cerebras/groq/cortensor-portal/cortensor-router/minimax/kimi/zai/
  deepseek with credential env names (verified 2026-12-18).
- **Tools + permissions**: READ_ONLY idempotent tool runs under the
  default policy without confirmation.
- **Sessions**: named session `deadline-sentinel-demo` persisted
  across runs; `sessions list` shows it active.
- **Diagnostics**: `status readiness` 8 checks, 0 blocked.
- **Rough edge 1**: `Agent.run` before `config init` raises
  `ConfigManagerError: config file not found: .../agents.json` —
  correct, but the message doesn't suggest the one-line fix
  (`openminion config init --provider echo`). Suggest adding that hint.
- **Rough edge 2**: `dir(openminion)` doesn't list `Agent`/`tool`
  (lazy loading) although the documented import works — confusing
  for first-time SDK users exploring in a REPL.
- **Not yet tested**: real model provider run (no free key/Portal
  access on this machine at build time — see STATUS.md), memory
  block, cron substrate.
