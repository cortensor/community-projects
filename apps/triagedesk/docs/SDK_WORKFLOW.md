# SDK workflow

Exact OpenMinion 0.1.27 call graph for one TriageDesk run:

1. `openminion setup --no-chat --provider groq --model openai/gpt-oss-20b`
   writes project config to `./.openminion/agents.json` (provider, model,
   action policy, storage). No secret is stored in the file; the key comes
   from the `GROQ_API_KEY` environment variable at run time.
2. `app.py` builds `Agent(instructions=..., tools=[score_issue, find_similar],
   forced_tools=["score_issue", "find_similar"], output_type=TriageVerdict,
   session_id=...)` and uses it as a context manager, so the runtime and the
   run-scoped tool registrations are cleaned up on exit.
3. `agent.run(prompt, timeout_seconds=240, approval_callback=...)`:
   - the model must call both `@tool(min_scope="READ_ONLY", idempotent=True)`
     tools (forced), so labels/severity/duplicates come from deterministic
     Python, not model invention;
   - the approval callback fails closed (returns False) - TriageDesk is
     read-only and should never need write approval;
   - the final answer is decoded into the Pydantic `TriageVerdict` model;
     a schema mismatch raises `AgentOutputValidationError` with the raw text.
4. Result identity (`session_id`, `run_id`, `run_state`) is printed to stderr
   for traceability. `--followup` sends a second turn on the same
   `session_id` to demonstrate session continuity.
5. Failures are typed and visible: `ProviderError` (with `code`/`message`,
   e.g. a real HTTP 404 for a retired model), `TurnTimeoutError` (caller
   deadline), exit codes 2/3/4 respectively - never a silent empty answer.

Provider switching is config-only: re-run `openminion setup` with
`cortensor-portal`, `openrouter`, or `ollama` and the same `app.py` runs
unchanged. `--model provider:model` overrides per run.
