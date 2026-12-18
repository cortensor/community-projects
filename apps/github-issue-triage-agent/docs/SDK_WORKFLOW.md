# SDK Workflow — GitHub Issue Triage Agent

Built on the OpenMinion 0.1 Python SDK (`openminion==0.1.22`).

1. **Fetch (tools):** `fetch_open_issues` / `fetch_issue` are read-only
   `@tool` functions hitting the real GitHub REST API. Results are kept
   compact because the runtime truncates large tool results before they
   reach the model's context. Issue text is marked untrusted data.
2. **Triage (agent turn):** the agent classifies each new issue and
   returns verdicts through a `submit_verdicts` tool whose argument is
   the `TriageBatch` Pydantic schema. Function-calling schema
   enforcement validates verdicts as they arrive; a malformed verdict
   is a tool error the model can fix. `output_type=` is deliberately
   avoided (soft hint on the OpenAI-compatible adapter; its failure
   path discards complete work).
3. **Assemble (deterministic Python):** the Markdown report is built
   outside the model, so format is stable and unit-tested.
4. **Approve & save (CLI gate):** the report is written only after
   explicit human approval (interactive prompt or `--yes`), then
   verified byte-for-byte. The gate lives in the CLI, not inside an
   agent turn, so it cannot be bypassed or lost on turn failure.
5. **Memory:** `triage-state.json` remembers triaged issues per repo;
   re-runs only triage new issues (zero model calls when none).
   Each run uses a fresh session id.
6. **Provider-neutral:** developed against DeepSeek
   (`deepseek-v4-flash`) via an OpenMinion provider profile; any
   provider (OpenAI, Anthropic, OpenRouter, Ollama, Cortensor Portal)
   works by pointing `--home` at another profile. Config stores only
   the env-var name for the API key.
