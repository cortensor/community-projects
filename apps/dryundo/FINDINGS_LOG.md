# Findings log

openminion 0.1.27. No provider API key. Nothing here is a live Groq, OpenRouter, or Cortensor transcript.

| When | What happened | Expected | Actual |
|---|---|---|---|
| Install | `import openminion` | 0.1.27 | 0.1.27 |
| `config init --provider echo` | Profile name | Profile id `echo` | Profile id `openminion`, provider `echo`. `agent_id="echo"` raises `Unknown agent profile 'echo'`. |
| Echo + `forced_tools` | Tool runs | `ping_tool` called | `tool_calls_count` `"0"`, text `openminion: …`, function not called |
| Echo + `output_type` | JSON model | `Verdict` instance | `AgentOutputValidationError`, `raw_text` is the echo line |
| Two profiles, one session | Second turn | Isolated or a clear error | `Session 'shared-sess' belongs to agent 'openminion', not 'groq'` |
| Two profiles, no `default_agent` | Runtime boots | A config error about the default | `multi-agent config requires explicit 'default_agent'` during plugin startup |
| `subagent(memory_posture="read")` | Child with memory | A bound grant or a documented rejection | `developer subagent memory grants are not bound in v1` |
| `Handoff(name="reviewer")` | Tool name | `transfer_to_reviewer` | `reviewer`. The prefix is only applied when `name` is omitted. |
| `doctor --json` | Echo profile | Healthy or a hard fail | ok, 22 ok / 3 warn / 0 fail. Identity bundle missing is a warning; turns still run. |
| `doctor --check-turn` | Smoke turn | A real turn | Succeeded, 156 ms, model `brain-orchestrator`, provider `echo` |
| Approval on echo | Pause for `apply_migration` | Callback runs | Not observed. Echo makes no tool call. Not run against a real model. |
| Groq default model | `llama-3.3-70b-versatile` in a fresh config | A model the key can call | Not re-tested. No `GROQ_API_KEY`. |
| Cortensor ids | Portal vs runtime | One provider id | `setup --list-providers` has `cortensor-portal` and `cortensor-router`. Runtime `SUPPORTED_PROVIDERS` has `cortensor` only. |

Moved into `BUILDING_BLOCKS_TESTED.md` and `WHAT_WE_LEARNED.md`. No upstream issue filed.
