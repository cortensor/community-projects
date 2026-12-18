# Building Blocks Tested

Environment: OpenMinion 0.1.25, Python 3.12, Linux x86_64.
Model/provider used for the recorded demo: see `docs/SUBMISSION.md`.

## Tested and worked

- **Agent execution** — `Agent(...)` context manager, lazy runtime creation,
  clean close, `result.session_id` / `result.run_state` reported.
- **Tools** — `@tool(min_scope="READ_ONLY", idempotent=True)` decorated
  functions exposed run-scoped via `tools=[...]`; `forced_tools` made the
  first turn call `analyze_log` instead of answering from the prompt.
- **Permissions / approval** — `WRITE_SAFE` write tool plus
  `approval_callback`: the runtime pauses, shows the exact request, and only
  writes on an operator yes (`--yes` pre-approves for demo/CI). Read-only
  tools ran without a prompt, as documented.
- **Sessions** — explicit `session_id`; a follow-up turn in the same session
  answered "most urgent check" from context without re-sending the log.
- **Structured output** — `output_type=HandoverBrief` (Pydantic) returned a
  validated `result.output`; the brief fields map 1:1 to the report markdown.
- **Diagnostics** — `ProviderError` / `TurnTimeoutError` /
  `AgentOutputValidationError` caught separately with distinct exit codes;
  per-turn `timeout_seconds` respected.
- **Provider config** — `openminion config init --provider echo` and
  `openminion setup --list-providers --json` worked; provider list includes
  `cortensor-portal` (optional for qualification, not used here).

## Rough edges found

1. **Echo provider + typed output fails opaquely for beginners.** With the
   echo config, the run raises `AgentOutputValidationError` whose raw text is
   just the echoed prompt. Correct behavior, but a hint like "echo provider
   cannot produce structured output; configure a real model" would save
   first-time builders a debugging cycle. Repro: `openminion config init
   --provider echo --force && python agent.py examples/sample_shift_log.csv`.
2. **Approval request shape is not obvious.** The `approval_callback`
   argument's type/fields are not shown in the quickstart; we print the whole
   request object so the operator sees exactly what is being approved.
   A documented example payload would help.
3. **Free-tier pacing is on the builder.** Small/free model tiers rate-limit
   hard; the SDK retry does not pace to a 45–60 s window. A documented
   `approval_callback`-style hook or provider-level `min_interval_seconds`
   would make free-tier demos more reliable. (Observed with free endpoints
   during development; the recorded demo provider is in SUBMISSION.md.)
4. **Write scope naming.** `WRITE_SAFE` vs `dangerous=True` overlap is not
   explained in the quickstart; we used `min_scope="WRITE_SAFE"` +
   approval callback and it behaved as expected.

## Not tested

- Cortensor Portal / Gemma4 (optional, access-limited; not penalized).
- Delegation/handoffs and bounded subagents — single-agent workflow by design.
- Memory bundles beyond session continuity.

## Measured rough edges (2026-12-18, local qwen2.5:1.5b via Ollama)
- Structured `output_type` is not enforced with the ollama provider's
  fallback tool-call strategy: model answered in prose (correct numbers,
  wrong format) -> `AgentOutputValidationError`. Workaround shipped:
  deterministic analyzer guardrail owns status/flags; model prose fills
  headline/cause. qwen2.5:0.5b was too weak (echoed "openminion: start").
- `output_type` applies to every turn of the Agent, so prose follow-up
  turns in the same Agent also fail validation; use a second free-text
  Agent on the same session_id for follow-up/write turns.
- First run hallucinated status "success" with no flags despite forced
  tool call; guardrail override fixed it. Never trust small-model numbers.
- Approval callback is invoked with 3 positional args by the runtime
  (undocumented in the quickstart): `approve(request)` raised TypeError
  inside the write turn and surfaced as RUNTIME_ERROR state-machine text
  with exit code 0. Use `approve(request, *args)`.
  (Our first fix shadowed argparse `args` — callback signature is
  `(tool_name, args, approval_id) -> bool` per api/agent.py.)
