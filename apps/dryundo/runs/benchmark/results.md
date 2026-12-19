# DryUndo benchmark

Engine, diff, checksum proof, and denial ran on real SQLite files. No model API key was set, so verdict text is the deterministic replay author and provider comparison was not run.

- Cases: 17
- Verdict accuracy: 17/17
- Rollback status: 17/17
- MATCH cases detected: 6/6
- MISMATCH cases detected: 9/9
- Denial enforcement: 16/16
- Median dry-run latency: 58.41 ms
- p95 dry-run latency: 60.266 ms
- Provider comparison: not run (no model API key in this environment)

| id | expected | verdict | rollback | losing | ms | deny unchanged |
|---|---|---|---|---:|---:|---|
| f01-add-column | safe | safe | MATCH | 0 | 58.979 | true |
| f02-drop-email | destructive | destructive | MISMATCH | 1204 | 57.904 | true |
| f03-split-name | destructive | destructive | MATCH | 1204 | 67.291 | true |
| f04-price-integer | destructive | destructive | MISMATCH | 36 | 59.818 | true |
| f05-daily-totals | irreversible | irreversible | MISMATCH | 360 | 54.894 | true |
| f06-drop-parent | destructive | destructive | MISMATCH | 8 | 60.266 | true |
| f07-drop-note-body | destructive | destructive | MISMATCH | 18 | 58.41 | true |
| s08-create-audit | safe | safe | MATCH | 0 | 57.44 | true |
| s09-index-only | safe | safe | MATCH | 0 | 59.093 | true |
| s10-default-column | safe | safe | MATCH | 0 | 59.028 | true |
| s11-delete-debug-logs | destructive | destructive | MISMATCH | 16 | 55.289 | true |
| s12-rename-level | safe | safe | MATCH | 0 | 56.759 | true |
| s13-bad-backfill | destructive | destructive | MISMATCH | 36 | 58.913 | true |
| s14-round-balances | destructive | destructive | MISMATCH | 24 | 58.15 | true |
| s16-broken-rollback | irreversible | irreversible | MISMATCH | 0 | 59.452 | true |
| s17-down-fails | failed | failed | DOWN_FAILED | 0 | 48.086 | true |
| s18-up-fails | failed | failed | UP_FAILED | 0 | 12.864 | n/a |
