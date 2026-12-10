# What We Learned

- **Make auxiliary model calls visible to SDK users.** The default fact
  extraction call used the same provider as the workflow. Expose a compact
  per-phase request summary through `AgentRunResult`, with phase, duration and
  outcome. Include the opt-out in the lightweight embedding quickstart.
- **Distinguish turn completion from business success.** We observed a
  completed turn with no executed lookup. Expose a structured list of executed
  SDK tools, including tool name, status, and whether a call was required. That
  would allow applications to validate the workflow outcome without capturing
  tool invocations in a closure.
- **Document compatibility for local OpenAI-compatible servers.** A reference
  matrix of model, server version and native/fallback tool strategy would
  shorten setup. Include provider-side grammar errors in troubleshooting and
  show a safe way to correlate them with a run.
- **Use the model for interpretation and Python for coordination rules.**
  Provenance is visible when assignments come from the lookup and the model
  cannot write the board. The same division applies to agent workflows that
  propose changes in a Cortensor builder tool or other shared system.
