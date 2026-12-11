# What We Learned

- **Document the executed-tool evidence that already exists.** Finding 3 in
  [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md): 0.1.26 already puts
  `tool_execution_count`, `tool_verified` and `tool_results` in turn metadata,
  but neither the docs nor `AgentRunResult` mention them. Promoting them to
  typed `AgentRunResult` fields (e.g. `result.tools_executed`) would let every
  application distinguish "turn finished" from "workflow succeeded" without
  undocumented reads or closure hacks. CareRelay's `evaluate_result` shows the
  pattern working.
- **Make auxiliary model calls visible.** The default fact-extraction call
  used the same provider as the workflow (Finding 1). A compact per-phase
  request summary on `AgentRunResult`, plus the opt-out in the lightweight
  embedding quickstart, would save diagnosis time on small models.
- **Document compatibility for local OpenAI-compatible servers.** A reference
  matrix of model, server version and native/fallback tool strategy would
  shorten setup (Finding 2). Include provider-side grammar errors in
  troubleshooting and show a safe way to correlate them with a run.
- **Use the model for interpretation and Python for coordination rules.**
  Provenance is visible when assignments come from the lookup and the model
  cannot write the board. The same division applies to agent workflows that
  propose changes in a Cortensor builder tool or other shared system.
