# Demo video script (target 2:30, hard limit 1–5 min)

Record terminal full-screen, your own voice, no AI presenter/voice.

- **0:00–0:20 Hook.** "I'm a small architect. A contractor claims 80% of the
  structure milestone. Do I pay? TerminGuard answers — and the model never
  decides the money."
- **0:20–0:50 Deterministic check.** Run
  `python -m termin_guard check examples/claim.json`. Point at: earned 28%,
  payable 14%, PARTIAL, missing rebar checklist, 50% held.
- **0:50–1:40 Real model run.** Run
  `NO_PROXY=localhost,127.0.0.1 python -m termin_guard agent examples/claim.json --approve-writes`.
  Narrate: OpenMinion agent calls the READ_ONLY check tool first, quotes the
  verdict, then the dangerous write tool asks approval before writing
  `outbox/report.md`. Show the report file.
- **1:40–2:10 Tests + blocks.** `pytest -q` (9 passed). Flash
  BUILDING_BLOCKS_TESTED.md: Agent, providers, tools, permissions, sessions,
  skill, diagnostics — plus 4 reproducible rough edges.
- **2:10–2:30 Close.** "Free to reproduce, zero keys. Switch
  `--provider cortensor` with a Portal key. The model explains; the tool
  decides the money."

Upload (YouTube unlisted/public or Loom), paste link into PR body + DoraHacks.
