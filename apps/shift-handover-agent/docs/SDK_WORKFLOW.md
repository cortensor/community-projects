# OpenMinion SDK workflow

SDK: `openminion==0.1.25` (pinned in `requirements.txt`), Python 3.12.

1. **Tools as decorated functions.** `analyze_log` and `equipment_limits` are
   `@tool(min_scope="READ_ONLY", idempotent=True)`; `write_report` is
   `@tool(min_scope="WRITE_SAFE", idempotent=False)`. They are exposed only
   for the run via `Agent(tools=[...])`.
2. **Forced first tool.** `forced_tools=["analyze_log"]` guarantees the model
   grounds its brief in deterministic analysis instead of guessing from the
   prompt. The instruction also forbids inventing readings.
3. **Typed output.** `output_type=HandoverBrief` (Pydantic) returns
   `result.output` with validated `status`, `headline`, `critical_flags`,
   `likely_cause`, `next_shift_actions`. Validation failure raises
   `AgentOutputValidationError` and we print the raw model text instead of
   silently inventing a brief.
4. **Explicit session.** `session_id="shift-handover-demo"`; a follow-up
   turn in the same session ("single most urgent check?") answers from
   context. A fresh session ID per shift/log is the recommended strategy.
5. **Approval-gated write.** The report write is a separate turn that calls
   `write_report`; `approval_callback` shows the runtime request and asks the
   operator (`--yes` pre-approves for demo/CI). Read-only tools need no prompt.
6. **Failure surfaces.** `ProviderError` (code + message) and
   `TurnTimeoutError` are caught separately; per-turn `timeout_seconds=180`.
7. **Clean lifecycle.** `with Agent(...) as agent:` closes the runtime;
   run identity (`session_id`, `run_state`) is printed for the demo log.
8. **Provider portability.** Any tool-capable provider configured through
   `openminion setup` works; `--model provider:model` overrides per run.
   Cortensor Portal (`cortensor-portal` provider) is a drop-in when access
   is available — it was optional for qualification and not required here.
