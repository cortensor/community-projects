# OpenMinion overview

OpenMinion is a Python-first, local-first runtime for running tool-using AI
agents on your own machine. One shared runtime spans the CLI, the Python API,
the HTTP API, and daemon-backed workflows.

The 0.1.x line is a public preview. The documented Python surface is
`Agent`, `APIRuntime`, `tool`, `subagent`, `Handoff`, `MemoryBundle`,
`OpenMinionConfig`, `ProviderError`, `TurnTimeoutError`, and
`AgentOutputValidationError`.

## Core ideas

- **Agent**: the high-level facade. You give it instructions, tools, and an
  optional output type, then call `run(message)`. It creates its runtime
  lazily, registers your tools only for the run, returns the result to your
  process, and closes the runtime when the `with` block ends.
- **Tools**: normal Python functions decorated with `@tool`. The decorator
  records a minimum scope (`min_scope`) and whether the function is
  idempotent. Scopes feed the runtime approval policy.
- **Sessions**: every run belongs to a session. An `Agent` gets a new isolated
  session ID by default; pass `session_id=` to keep continuity across turns,
  or override it per call.
- **Structured output**: pass a Pydantic model as `output_type=` and read the
  validated object from `result.output`. A reply that does not match the
  schema raises `AgentOutputValidationError` and keeps the raw text.
- **Providers**: model backends are configuration, not code. The same agent
  can run against hosted APIs, a local model, or the credential-free echo
  provider by changing the configured provider.

## What this assistant uses

This project uses `Agent` with decorated tools, a stable session ID for
follow-up questions, structured output (`Answer`), per-run timeouts, and an
approval callback for the one tool that writes files. See
`FEEDBACK.md` for the building blocks tested and what we learned.
