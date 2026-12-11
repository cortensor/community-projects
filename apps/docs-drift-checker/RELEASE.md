# Release notes

## v0.1.1 (2026-12-11)

- Pinned `openminion==0.1.25`; findings re-checked on 0.1.25 (5 still reproduce).
- Real-run reports on openminion-examples and openminion-eval, each finding checked by hand.
- `claims_checked == 0` fails with `NoWorkDone` instead of passing CI.
- Docs-only folders are no longer hidden as sub-projects; `tests/` and `scripts/` flags are ignored.
- `result.stats` per turn printed to stderr; 7 new offline tests for `check()` and the tools.

## v0.1.0 (2026-12-04)

- Agent with 5 read-only tools and an approval-gated report write.
- Two-turn flow: tool work, then JSON (`DriftReport`).
- `--ci` mode (exit 1 on HIGH findings) and a GitHub Actions example.
- `eval.py` with a planted-drift repo and a clean control repo.
