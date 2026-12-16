# Project Status – Tallyman

**Maintainer:** @RaYYeR220
**Current Version:** v0.1.0
**Status:** Active

## Current state

- Verifies shipped OpenMinion fixes on the published PyPI wheel, with the previous release as a negative control.
- Runs end to end with `openminion==0.1.26`: resolve releases → OpenMinion agent authors and trial-runs a probe → fresh re-run → verdict and closure-ready report.
- Sweep over every `status:awaiting-release` issue, backtest against the maintainer's past decisions, regression watch on new releases, static release board.
- Offline test suite (`pytest`), reproductions for the OpenMinion findings under `repro/`.

## Next steps

- A docs leg: check documentation-only fixes against the docs at the release tag (today they are reported as not verifiable on the wheel, with the file list).
- Run the regression watch from a scheduler once OpenMinion publishes its plugin authoring surface.
- A container sandbox for the probe runner (currently process-level isolation).
- More platforms for the second leg (macOS).

## Known issues

- Probes are model-written; a probe can cover less than the acceptance note asks (each check's claim is shown next to the note).
- Model-backed checks use a scripted local endpoint, not a live provider.
- Items that need PostgreSQL, Kubernetes or an old SQLite are reported as not verifiable here.
- Checks that depend on what a session's compacted context keeps can be timing-dependent under load (#941 c12).
