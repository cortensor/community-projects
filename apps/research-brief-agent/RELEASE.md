# Release Notes: Research Brief Agent

## v0.1.0 - 2026-12-18
- `gather_sources` tool registered with the OpenMinion SDK at `READ_ONLY`
  scope; reads operator-supplied public HTTPS URLs or local UTF-8 notes, or
  requests up to two English Wikipedia introductory extracts.
- Agent run via `openminion.Agent.run` in a fresh session with
  `forced_tools=["gather_sources"]`, so evidence collection always goes
  through the SDK tool dispatch.
- Brief output validated with a Pydantic schema; cited source IDs are checked
  against the retrieved evidence set before Markdown rendering.
- Operator-gated save: full preview first, explicit `y`/`yes` writes a
  timestamped Markdown brief to `output/`; Enter/`no`/EOF discards the draft.
- JSON session log per run with tool completion, source IDs or failures, SDK
  run/thread IDs when available, elapsed time, and the save decision.
- `run.sh` one-click example against the checked-in Ollama profile
  (`config/ollama.json`, `qwen2.5:3b-instruct`).
- Demo video: real model-backed run, 2:07 (`docs/demo/research-brief-agent-demo.mp4`).
- Offline test suite: 28 tests passing.
