# EvidenceDesk — OpenMinion SDK workflow

## OpenMinion SDK workflow used

- `Agent(instructions, tools, output_type, session_id, config_path)` with
  context-manager cleanup; `agent.run(..., timeout_seconds, approval_callback)`.
  Two agents share one `session_id`: a gatherer with read-only tools and
  no typed output, then a verdict agent with `output_type` and no tools.
  `forced_tools` is deliberately not used: on 0.1.25 forcing the
  `WRITE_SAFE` packet tool broke the approval callback entirely, and
  combining tool calls with `output_type` in a single turn made the model
  reply in markdown / wrong-shape JSON (finding 3 in
  `BUILDING_BLOCKS_TESTED.md`).
- `@tool(min_scope="READ_ONLY", idempotent=True)` for grounding tools;
  `@tool(min_scope="WRITE_SAFE")` for the packet writer, gated by
  `approval_callback(tool_name, args, approval_id) -> bool`.
- `subagent(parent, instructions, tools=[], output_type=ReviewerOpinion)` for
  the bounded reviewer.
- Typed output via Pydantic `output_type`; `AgentOutputValidationError`,
  `ProviderError`, and `TurnTimeoutError` handled explicitly.
- Explicit `session_id` per verification; duplicate memory is application
  state (SQLite), deliberately separate from session history.
- `result.stats` surfaced in demo output for diagnostics; `result.metadata`,
  `result.thread_id`, and `result.run_id` are available on every result
  (the repros print the IDs).

See [`BUILDING_BLOCKS_TESTED.md`](BUILDING_BLOCKS_TESTED.md) for what worked,
what broke, and repros, and [`WHAT_WE_LEARNED.md`](WHAT_WE_LEARNED.md) for
actionable feedback. Submission checklist and demo-video script:
[`SUBMISSION_NOTES.md`](SUBMISSION_NOTES.md).
