# TriageMinion — Release notes

## v0.1.0 — 2026-12-13

First public release, submitted for Cortensor Hackathon #5.

- OpenMinion 0.1 Python SDK agent that triages GitHub issues: the model
  itself assigns each issue a category (bug / feature / docs / security /
  question), a priority (P0–P3), suggested labels, missing information,
  and a one-line reason.
- Three `@tool` functions: `get_issue_page` (paged reads, 4 issues per
  call), `record_triage` (structured, enum-validated decisions), and
  `save_report` (renders the Markdown report; refuses while decisions
  are missing).
- Live GitHub fetch via the public REST API, plus JSON-file input and a
  fully offline mode.
- Disclosed fallback repair for decisions a model run leaves unrecorded.
- Separate, opt-in label/comment apply step (dry-run by default, owner's
  own repos only).
- 35 offline pytest tests.
- Demo video (2:22, real model-backed run): https://youtu.be/CatYoPCl5io
- Building-block findings and lessons: `BUILDING_BLOCKS.md`.
