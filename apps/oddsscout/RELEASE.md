# Release — OddsScout

## v0.1.0 — 2026-12-12

- OpenMinion 0.1.26 agent: announcement field extraction
  (schema-validated, tolerant parsing, one retry) and ranking brief
  written from pre-computed numbers.
- Deterministic core: win odds / EV, free-only + expiry filtering,
  ranking, entered-ledger dedup (7 unit tests).
- Approval-gated write tool (`dangerous=True` + `approval_callback`).
- One-run demo (`scripts/demo.py`), example inputs, 2:13 demo video.
- Building Blocks Tested and What We Learned notes from real runs.
