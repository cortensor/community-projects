# Building Blocks Tested — TriageMinion

SDK `openminion==0.1.25`, Python 3.12, Linux. Models: Groq free tier
(`openai/gpt-oss-20b`, `openai/gpt-oss-120b`, `qwen/qwen3.8-27b`); `echo` for plumbing checks.
Full repros: https://github.com/simsue-labs/triage-minion/blob/main/docs/BUILDING_BLOCKS_TESTED.md

| Block | Exercised | Verdict |
| --- | --- | --- |
| Agent execution | `Agent(...)` context manager, `run(timeout_seconds=…)`, `AgentRunResult.stats` | solid; `stats` carries the per-turn token cost the report uses |
| Structured output | `output_type=` pydantic verdict model | works, but the `"agent: "` prefix on `.text` defeats validation on the first pass |
| Tools | `@tool` READ_ONLY and WORKSPACE_WRITE, `ERROR:` string returns | good API; an error string keeps the turn alive, a raised exception does not |
| Permissions / approval | `@tool(dangerous=True)` + `approval_callback` | excellent gate; nothing leaves the machine without an operator decision |
| Sessions / memory | durable `session_id`, memory on the second run | silent failure when the id contains `:` or `/` (reported, fix PR upstream) |
| Delegation | `subagent(parent, name=…, timeout_seconds=…)` | usable and deadline-bounded |
| Diagnostics | `doctor --check-turn`, gateway log, `request_id` | best-in-class onboarding; misleading when a 413 is really a per-minute limit |
| Providers | `setup --list-providers --json`, per-agent model | catalogue is machine-readable; the per-agent `model` is not honoured |

## Configuration layer (re-tested 2026-12-10)

| Exercised | Worked | Did not |
| --- | --- | --- |
| `config init` in a fresh project dir | writes a valid config, prints the path | never says *project-scoped*; the README says `~/.openminion` |
| `providers.<p>.model` vs `agents.<id>.model` | both keys accepted | the provider value wins silently; the agent value is dead |
| `OPENMINION_HOME` | SDK reads `$OPENMINION_HOME/agents.json` | it is the project root, not the `.openminion` directory (doubled path in the error) |
| 8k TPM, 9 tool calls | retry layer paces the run to completion (4–6 min) | the two limit errors (413 fatal, 429 retried) look like different problems |




