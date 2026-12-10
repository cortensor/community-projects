# What We Learned — TriageMinion

Actionable feedback for OpenMinion 0.1 from a real build (`openminion==0.1.25`).
Full write-ups, code references and repros:
https://github.com/simsue-labs/triage-minion/blob/main/docs/WHAT_WE_LEARNED.md

1. **`Agent.run().text` carries a `"<default agent>: "` prefix**, so `output_type` can never validate the raw reply and multi-agent output is mislabelled (upstream #567). Keep the body clean in the API envelope and expose the speaker as `result.metadata["agent_name"]`.
2. **A `/` in a `session_id` silently disables memory** — only a warning, no error. Filed as openminion/openminion#999 with fix PR #1000.
3. **Rate limits are reported inconsistently**: a tokens-per-minute block arrives sometimes as a typed `RATE_LIMITED` (retried) and sometimes as `HTTP 413 Request too large` (fatal), and the message is truncated before the limit numbers.
4. **A one-shot SDK request can come back as the task-entry clarify question** instead of an answer; the reason code is `invalid_task_context_update`.
5. **`AgentOutputValidationError` throws away the billed turn** — no raw text, no retry hook.
6. **Provider-level tool-call failures kill the turn**; one malformed tool-call argument is enough. A bounded retry with the error text would save the run.
7. **`doctor --check-turn`** is the fastest way to prove a provider key works, but it does not exercise tool calling, which is where most provider incompatibilities show up.

## Configuration layer (2026-12-10)

8. **`config init` silently writes a project-scoped config** (`./.openminion/agents.json`) while the README describes `~/.openminion/agents.json`. Print the scope, and add `openminion config which`.
9. **The per-agent `model` is ignored**: with `agents.openminion.model = openai/gpt-oss-20b` and `providers.groq.model = <nonexistent>`, the request goes out on the nonexistent model and returns HTTP 404.
10. **`OPENMINION_HOME` is the project root**, not the `.openminion` directory; the failure does not say so.
11. **Budget rule**: 9 tool calls × ~3.5k prompt tokens is 4–6 minutes on 8,000 TPM. A `--context-budget` flag or a preflight would replace trial and error.

## For Cortensor

Portal's OpenAI-compatible routes document no tool calling, so a tool-using agent cannot be demonstrated there yet — worth saying next to the "encouraged hosted path" line.
