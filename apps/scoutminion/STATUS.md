# STATUS — ScoutMinion

- **Status:** active; submission-ready for Cortensor Hackathon #5 (2026-12-19).
- **Version:** 0.1.0
- **Working:** delegation to bounded extractor subagents, allowlist-gated
  `fetch_listing` tool, typed structured output with repair layer,
  deterministic fact anchors, criteria scoring with reasons, persistent
  seen-store (NEW/CHANGED/SEEN), Markdown brief + JSON diagnostics.
- **Verified:** 15/15 unit tests pass; recorded real-model runs extracted
  4/4 fixture listings (`examples/`).
- **Known issues:** small open-weight models occasionally drift on
  name/platform fields, making NEW/CHANGED labels noisy (fuzzy key
  matching planned). Six OpenMinion SDK findings are documented in the
  README ("What we learned").
- **Roadmap:** fuzzy seen-store matching, live-fetch demo against real
  listing pages, optional Cortensor Portal model path.
