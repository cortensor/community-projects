# Release Notes – repro-check

## v0.1.0 – 2026-12-03

First public release, built for Cortensor Hackathon #5 on openminion==0.1.25.

- One-turn agent with two tools: a forced issue search, then a typed verdict in a later tool call of the same turn.
- Application-owned rules: a checklist item counts only if its passage is in the draft and is more than a section heading; one passage proves one item; a duplicate counts only if the search returned that issue number; `ready` does not survive a failed core check or a confirmed duplicate.
- Search adds any-keyword matches when fewer than five issues match all keywords.
- 45 tests, four reproduction scripts in `repro/`, five sample drafts, recorded runs in `runs/`.
- Demo video rendered from the recorded terminal session (`docs/demo.mp4`).
