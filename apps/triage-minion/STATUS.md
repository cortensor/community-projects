# Project Status – TriageMinion

**Maintainer:** @antjs2109-make
**Current Version:** v0.1.0
**Status:** Active (Cortensor Hackathon #5 entry)

---

## Current State

- TriageMinion runs on the OpenMinion 0.1.26 Python SDK: six `@tool` declarations with
  risk scopes, an `Agent` digest turn, and an `approval_callback` gate in front of the
  irreversible `queue_reply` tool.
- `python3 -m triage_minion.cli` processes the 8 sample requests: 6 queued, 2 held for a
  human (contract requests and high-risk items).
- `python3 -m pytest -q`: 16 passed.
- The default run uses the credential-free `echo` provider, so no API key is needed.

## Next Steps

- Run the digest turn on a real model through the bundled Cortensor (Portal) provider by
  setting `CORTENSOR_API_KEY` in the environment.
- Record a live screen capture of the model-backed run to replace the terminal replay in
  `demo/`.

## Known Issues

- On the `echo` provider, `forced_tools` is silently skipped and the action policy cannot
  be exercised offline (see `docs/BUILDING_BLOCKS_TESTED.md`, findings 1–3).
- `Agent(approval_callback=...)` is call-scoped only; there is no constructor-level
  default (finding 5).
