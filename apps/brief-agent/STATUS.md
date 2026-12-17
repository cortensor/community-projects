# Status — BriefAgent

- Version: 0.1.0
- State: working, verified end-to-end 29 Nov 2026 (live pytest 5 passed,
  two cited briefs in `examples/`).
- Runtime: OpenMinion SDK 0.1.24 (Python), real inference, no mocks.
- Cortensor Portal preset wired and key-ready (`CORTENSOR_API_KEY`);
  native inference pending a Portal key (optional for qualification).
- Known issues: see `docs/BUILDING_BLOCKS_TESTED.md` (freshness-guard
  stalls on reasoning models, NO_PROXY IPv6 parsing, session-id charset).
- Roadmap: exercise the Cortensor preset once a Portal key is available;
  structured dated-evidence output for the freshness gate.
