# Cortensor Hackathon #5 — AI Missy CareRelay

CareRelay helps a family hand off clinic transport, accompaniment and
essentials shopping. The reference workflow uses a synthetic roster and a real
local model. OpenMinion interprets the request and invokes the read-only
availability lookup. The family approves the proposal in the terminal, and a
SQLite board tracks acceptance, pending reminders and completion.

## Review materials

- Public source and setup: https://github.com/freshcanibowl/CareRelay
- Hackathon PR: https://github.com/cortensor/community-projects/pull/164
- Working example: default Wednesday request in `README.md`
- Demo: `demo/care-relay-demo.mp4` (95 seconds)
- SDK and model evidence: `BUILDING_BLOCKS_TESTED.md` and `demo/transcript.txt`
- Product feedback: `WHAT_WE_LEARNED.md`
- Probe matrix: `PROBE_MATRIX.md` (8 deterministic offline probes; findings
  upstream as openminion/openminion #1095/#1104/#1105, fix PR #1096)

Highlights for reviewers:

- Finding 3 documents undocumented executed-tool metadata in the 0.1.26 SDK
  (`tool_execution_count`, `tool_verified`, `tool_results`), with reproduction
  steps, and CareRelay uses it in production code (`evaluate_result`) pinned
  by `test_metadata_gate.py`. Filed upstream as
  [openminion/openminion#1095](https://github.com/openminion/openminion/issues/1095)
  with a substantive fix attempt in
  [openminion/openminion#1096](https://github.com/openminion/openminion/pull/1096)
  (narrowed per the maintainer review to observed-evidence semantics).
  Further findings with maintainer-reviewed fix attempts: #1104 →
  [PR #1128](https://github.com/openminion/openminion/pull/1128) (reworked to
  the per-turn boundary), #1105 →
  [PR #1127](https://github.com/openminion/openminion/pull/1127) (review
  direction endorsed; compatibility table added).
- Eight offline unit tests plus CI on Python 3.11/3.12 keep the app
  reproducible without a model server.
- Portal and Gemma4 access were outside this run. The local OpenAI-compatible
  server runs the reference model on CPU, so the demo can be repeated without
  a hosted-model credential.
