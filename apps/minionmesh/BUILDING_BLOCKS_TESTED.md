# Building Blocks Tested — MinionMesh


Everything below was genuinely executed against a local Ollama model
(`qwen2.5:1.5b`) — evidence in `examples/run_transcript.txt`,
`examples/run1_fallback_transcript.txt`, `examples/probes_output.txt`, and
`examples/cli_surfaces.txt`. The credential-free echo provider was never
used as a stand-in for a model.

| Building block | How we exercised it | Result |
| --- | --- | --- |
| Agent creation from config profiles | `Agent(config_path=…, agent_id="researcher"/"critic"/"coordinator")` with per-agent `instructions` | Works; profiles select provider/model per agent |
| Custom tools via `@tool` | `list_sources`, `read_source` declared with `@tool(min_scope="READ_ONLY", idempotent=True)` | Tools execute and return corpus text (verified via the state store's `run.waiting_tool` events in two separate runs) |
| Tool-call strategies | Same desk run under `fallback` (default) and `native` | `fallback`: zero tool calls with qwen2.5:1.5b. `native`: tools fired in the focused test and in probe 3 |
| `subagent()` delegation | Researcher + Critic created as delegated children of the Coordinator (first two recorded runs) | Runs complete, but children inherit the parent profile (all sessions recorded `agent_id` "coordinator"), `a2a_completed_count` stayed 0, and the children never called their tools |
| Sessions / memory | Fixed `session_id` for the Coordinator; a follow-up question in the same session after the brief | Session persists in the local state store; follow-up answered from session context (in run 1 it answered gibberish — the underlying brief was itself unfiltered) |
| `run_stream` | `examples/probes.py` probe 1 | In 0.1.24 it returns a completed `AgentRunResult`, not an event iterator — iterating it raises `TypeError` after the run finishes |
| Provider error handling | Probe 2: agent pointed at `qwen2.5:99b-does-not-exist` | Clean `ProviderError` with the underlying HTTP 404 in the message; state store records `run.failed` |
| Tool error handling | Probe 3: `read_source("99_missing.md")` directly and via an agent | Direct: `FileNotFoundError` listing the available sources. Via agent: tool executed, error fed back, agent relayed it accurately |
| `forced_tools` | One researcher run with `forced_tools=["list_sources", "read_source"]` | Inconclusive: stopped after 20 min with no tool event recorded |
| CLI surfaces | `openminion --version`, `config init`, `tools list`, `doctor` | Captured in `examples/cli_surfaces.txt` |
| State store / events | Read `openminion.db` (`events`, `sessions`, `turn.outcome`) to verify tool calls and run outcomes | Became our ground truth for "did the tool really run?" |
