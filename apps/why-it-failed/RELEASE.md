# Release Notes: Why It Failed

## v0.1.0 (2026-12-18)

- `explain`: scan, decode, re-run, trace, classify, model turn, checked report.
- `repro/pruned_block.py`: reproduces openminion/openminion#1229 on 0.1.27 with no model and no key.
- The agent runs on `openminion==0.1.22`; the reproduction runs on 0.1.27. Both are hash-locked.
- Reports flag a model answer that says nobody has to act when the fixed rule disagrees.
