# What We Learned

- **The SDK's provider surface is genuinely provider-neutral and small:**
  one config file + `Agent(tools=[...])` is the whole integration. The
  `openrouter` preset (env key + model override) is the fastest free
  backend for this hackathon, and the `model` override is what makes a
  free-model fallback list trivial.
- **Forced first tool call is the right pattern for evidence-based
  agents:** it guarantees the model cannot verdict from the filename
  alone. Every verdict in the demo log cites tool measurements.
- **`Agent.run` is text-only in 0.1** — the model never sees pixels.
  For a QC agent this forces the honest split used here: deterministic
  measurements in tools, judgement in the model. Anything the tools
  cannot measure (hands/anatomy) must be flagged REVIEW, never
  auto-passed. Designing the tool surface around what is measurable —
  and saying so in the instructions — matters more than prompt polish.
- **Free-model operations are the fiddly part, not the agent code.**
  The free catalog churns, upstream rate limits hit without warning,
  the closure judge spends its own model call per turn, and 50
  requests/day caps full demo runs at roughly one per day. Spacing
  calls, unique session ids, a refreshed fallback list, and a parser
  tolerant of format drift turned repeated failures into a clean run.
- **Non-interactive runs need the approval callback.** The default
  write-confirmation policy is sensible for interactive use, but a
  scripted demo stalls silently without `approval_callback`. This
  deserves a louder place in the SDK docs.
- **The SDK writes runtime state next to the config file.** Passing
  `config_path="config/agents.json"` creates `config/.openminion/`
  (telemetry/state/policy SQLite DBs) beside it. Keep `.openminion/`
  gitignored and expect it in the project tree.
- **A heuristic that does not discriminate is worse than none.** The
  hero-contour measurement returns 0 on every sample image; the model
  happily cited it as evidence until the instructions explicitly
  forbade it. Tools should either measure something real or be removed.
- **Domain rules beat generic prompts.** The six QC rules come from a
  real rejection analysis with real numbers (accepted vs rejected
  Laplacian values, empty-centre thresholds, keyword caps). Encoding
  that evidence in instructions is what makes the verdicts useful.
