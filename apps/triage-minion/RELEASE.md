# Release Notes – TriageMinion

## v0.1.0 – 2026-12-05
- First public release; Cortensor Hackathon #5 submission.
- `Agent` + `output_type=TriageVerdict` structured verdicts per GitHub issue.
- Read-only `@tool`s bound to one repository; `subagent` duplicate detective.
- Approval-gated write-back (`@tool(dangerous=True)` + `approval_callback`).
- Idempotent re-runs via `runs/state.json` keyed on `updated_at`.
- `docs/BUILDING_BLOCKS_TESTED.md`, `docs/WHAT_WE_LEARNED.md`, 2 min 30 s demo video.

## v0.1.1 – 2026-12-10 (documentation)
- Addendum to `docs/WHAT_WE_LEARNED.md`: `config init` writes a project-scoped config without
  saying so; the per-agent `model` is ignored in favour of `providers.<provider>.model`;
  `OPENMINION_HOME` must be the project root; measured TPM pacing for tool-heavy runs.
- No runtime or API change.
