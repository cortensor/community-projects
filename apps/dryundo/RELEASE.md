# Release

## v0.1.0

First hackathon build of DryUndo, pinned to openminion 0.1.27.

- SQLite copy, canonical SHA-256 checksum, row and schema diff, rollback proof.
- 17 labelled fixtures, including a 1,204-row email drop, a recoverable name split, integer price casts, an irreversible daily rollup, a foreign-key drop, a broken down-migration, and up/down failures.
- Browser UI with Replay Mode, Approve / Deny, receipts, and a same-session follow-up.
- OpenMinion tools, coordinator, rollback-author subagent, reviewer handoff, approval bridge, and echo session stamp.
- Pytest suite, committed benchmark (`17/17` verdicts, `16/16` denies, median `58.41 ms`), doctor output, and one end-to-end trace.
- No live Groq, OpenRouter, or Cortensor call in this release. Documented as not run.
