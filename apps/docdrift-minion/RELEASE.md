# Release Notes: docdrift-minion

## v0.1.0 (2026-12-04)

- Scan of `from openminion ... import ...` lines and fenced CLI commands in
  Markdown and Python files.
- Three read-only tools on the OpenMinion 0.1 SDK: `check_import`,
  `check_signature`, `check_cli`.
- `write_patch`, which waits for a `y/N` approval in the terminal.
- Report built from a ledger of tool calls. Exit status `0`, `1` or `2`.
- Model findings listed for review in their own report section. Only scan
  findings set exit status `1`.
- Reports for the `v0.1.25` and `v0.0.2` docs, and one agent-pass report, in
  `reports/`.
- 27 tests.
- Pinned to `openminion==0.1.25`.
