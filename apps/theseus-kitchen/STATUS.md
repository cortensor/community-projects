# Project Status: THESEUS

**Maintainer:** @bilal-feroz
**Current Version:** v0.1.0
**Status:** Active, entry for Cortensor Hackathon #5

## Current State

- Five scenarios, and one planted defect that shows the checks work. It is labelled as synthetic everywhere.
- 21 live runs with a local model and the scripted runs are recorded with their evidence.
- Tests run on Windows and Linux in CI, with the real SDK and a real browser.
- Four bugs reported to OpenMinion: openminion/openminion#1080, openminion/openminion#1081, openminion/openminion#1097 and openminion/openminion#1098. The OpenMinion team confirmed all four on 11 December 2026.
- The fix PR for openminion/openminion#1097 is openminion/openminion#1102. The maintainer reran the tests and accepted the change at source-review level. Final approval and merge are still open.
- My fix proposals for the other three are posted there and wait for their decision.

## Next Steps

- Fix pull requests for openminion/openminion#1080, openminion/openminion#1081 and openminion/openminion#1098, once the OpenMinion team decides on the proposals.
- Report T-06 to OpenMinion.
- A run through Cortensor Portal, once there is access.
- A stronger model for the session scenario.

## Known Issues

- One workflow and one small model. A pass means that these checks held in these runs. It does not certify a release.
- With qwen2.5:3b the session scenario has not finished an order live, so it stays inconclusive.
