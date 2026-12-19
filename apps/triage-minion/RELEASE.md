# Release Notes – TriageMinion

## v0.1.0 – 2026-12-14
- Initial release for Cortensor Hackathon #5 (OpenMinion 0.1.26).
- `triage_minion/policy.py`: deterministic classification, urgency, missing-field check,
  risk level and due date for six office request types.
- `triage_minion/tools.py`: six OpenMinion tools with declared risk scopes
  (`READ_ONLY`, `idempotent`, `dangerous=True` for `queue_reply`).
- `triage_minion/pipeline.py`: triage → draft → `approval_callback` gate → queue, plus an
  `Agent(instructions, tools, session_id)` digest turn.
- Sample data (8 tickets), `out/report.json`, 16 pytest cases, 72-second demo replay,
  and the `docs/BUILDING_BLOCKS_TESTED.md` / `docs/WHAT_WE_LEARNED.md` notes.
