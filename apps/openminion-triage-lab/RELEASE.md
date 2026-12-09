# Release Notes – OpenMinion Triage Lab

## v0.1.0 – 2026-12-09

First public release, submitted to Cortensor Hackathon #5.

- `openminion-triage run` triages one issue with an OpenMinion `Agent` that uses three custom
  read-only tools, `forced_tools` and an `output_type` schema, and writes a run receipt.
- `openminion-triage probe` exercises 18 SDK building blocks and writes a diagnostics report
  with a recorded status for each.
- `openminion-triage demo` runs the whole sequence in one command, live or offline.
- `openminion-triage receipt` and `openminion-triage report` print a receipt or a report as
  markdown; `receipt --relink` recomputes the claim links of a recorded run.
- `openminion-triage bridge` is a local chat completions to Responses API bridge for gateways
  that serve only the Responses API.
- Pins `openminion==0.1.24`, because 0.1.25 stops JSON answers at the closure judge
  `[VERIFIED: https://github.com/openminion/openminion/issues/1050]`.
- Findings are in `docs/WHAT-WE-LEARNED.md`. The original SDK bug is reported upstream
  `[VERIFIED: https://github.com/openminion/openminion/issues/912]`, with a fix pull request in
  review `[VERIFIED: https://github.com/openminion/openminion/pull/975]`.
