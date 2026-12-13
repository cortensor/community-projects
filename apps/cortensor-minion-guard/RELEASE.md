# Release notes

## v0.1.0 (2026-12-13)

- Four OpenMinion `@tool`s: `inspect_git_workspace`, `scan_working_tree_secrets`, `probe_inference_endpoint` (READ_ONLY) and `write_preflight_report` (WRITE_SAFE, approval-gated).
- Two-stage `Agent` run: a tool stage, then a schema-only `PreflightVerdict` formatter with one bounded retry.
- `cortensor-guard` CLI with `--timeout` and `--save-report`.
- 7 offline unit tests and a 2.5-minute demo video (`docs/demo/cortensor-minion-guard-demo.mp4`).
