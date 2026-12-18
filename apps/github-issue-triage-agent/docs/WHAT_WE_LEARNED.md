# What We Learned

- **Typed tool channel beats `output_type=`:** on the
  OpenAI-compatible adapter, `output_type=` is only a soft
  prompt-level hint and its failure path discards substantively
  complete turns. Routing structured results through a tool with a
  Pydantic schema gives hard validation plus a recoverable error.
- **Tool results must stay small:** the runtime truncates large tool
  results before they reach the model's working context, so one bulk
  fetch silently loses issues. Fetching individually with compact
  payloads fixed it.
- **Approval gates belong outside the agent:** gating a save inside a
  second agent turn via `approval_callback` can be lost when a turn
  fails. Moving the gate into the CLI made it unbypassable.
- **Fresh session per run:** a failed run's history demonstrably
  degrades the next run; durable memory belongs in an explicit state
  store, not the chat session.
- **Environment traps mislead doctor:** a bracketed IPv6 entry in
  `NO_PROXY` breaks the SDK's pinned httpx and the error blames the
  provider/model. Sanitizing the env fixed it.
- Full evidence log: `BUILDING_BLOCKS_TESTED.md` (install, config,
  doctor, Agent facade, tools, approvals, structured output,
  sessions/memory, telemetry).
