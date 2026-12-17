# What We Learned — ShipDigest

- **Start from the echo provider, but know its limits.** Echo proves
  the runtime core (sessions, memory capture, metadata) in under a
  second, yet it hides real costs: one trivial turn already spends 4
  internal LLM calls (entry, 2× freshness_classify, reflect), and
  token usage is silently unmetered under echo. Budget for the
  internal calls before wiring a metered provider.
- **The two config surfaces disagree.** `config init` accepts the
  echo preset, `setup` rejects it. When a preset "does not exist",
  try the other surface before concluding anything.
- **Read `result.text`, never print the result object.** The
  `AgentRunResult` repr dumps tens of KB of raw metadata into logs.
  The metadata itself (run_id, call counts by purpose, memory
  envelope status) is genuinely useful — once you know it lives there.
- **A total-severity bug can hide behind a working smoke test.** Our
  echo run was green while every real provider failed before the
  first HTTP request (`InvalidURL: Invalid port: ':1]'`, openminion
  0.1.24 + 0.1.25). The most valuable artifact we produced is the
  standalone repro with ruled-out causes
  (`REPRO-invalid-url.md`): provider, config, base_url spelling,
  proxy env, network egress, and runtime core were each eliminated
  with a named test, including a negative-result experiment.
- **Error messages are part of the SDK surface.** The ProviderError
  named neither the URL, the provider, nor the failing stage, which
  turned a ten-minute first-run problem into an afternoon of
  instrumentation. Logging the exact URL at the wrap point would have
  collapsed the search.
- **Submission instructions need the same reproducibility as code.**
  The dedicated Hackathon #5 submission repo URL was never published
  in the docs; builders converged on `apps/<name>/` PRs to
  cortensor/community-projects. We followed that pattern.
