# Project Status: THESEUS

**Maintainer:** @bilal-feroz
**Current Version:** v0.1.0
**Status:** Active, entry for Cortensor Hackathon #5

## Current State

- Five scenarios, and one planted defect that shows the checks work. It is labelled as synthetic everywhere.
- 21 live runs with a local model and the scripted runs are recorded with their evidence.
- Tests run on Windows and Linux in CI, with the real SDK and a real browser.
- Two bugs reported to OpenMinion: openminion/openminion#1080 and openminion/openminion#1081. On 11 December 2026 the OpenMinion team confirmed both as bugs. My fix proposals, with more evidence, are posted there and wait for their decision.

## Next Steps

- Fix pull requests for the two reported bugs, once the OpenMinion team chooses between the proposed options.
- Report T-06 to OpenMinion.
- A run through Cortensor Portal, once there is access.
- A stronger model for the session scenario.

## Known Issues

- One workflow and one small model. A pass means that these checks held in these runs. It does not certify a release.
- With qwen2.5:3b the session scenario has not finished an order live, so it stays inconclusive.
