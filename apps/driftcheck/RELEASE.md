# Release history

## v0.1.0 — 2026-11-11
- First release for Cortensor Hackathon #5.
- Static pass: CLI lines walked through the real OpenMinion argparse tree, Python snippets checked with
  `ast` + `inspect`, inline API references resolved, links and anchors followed.
- Agent pass on the OpenMinion 0.1 SDK: investigator `Agent` with five read-only `@tool` functions,
  judge and reporter `subagent`s that record results through tool calls.
- Report, `findings.json`, GitHub-issue drafts and a run-to-run ledger (new / open / fixed).
- 27 tests against the installed package (no model needed); demo video 2:40.
