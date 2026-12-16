# Project Status

- **Project:** Promise Ledger (`promise-ledger`)
- **Version:** `0.1.0`
- **Status:** Working offline & live Gemini-verified MVP with zero-dependency Web UI (`promise-ledger ui`), filed upstream issues (`#1208`–`#1211`, `#1148` comment), and upstream fix patches verified on `openminion` `dev`
- **Target Runtime:** `openminion==0.1.27` on Python 3.11+ (verified on Python 3.14.7, Windows 10 Pro `10.0.19045`)

## Completed
- Deterministic core pipeline (`notes`, `grounding`, `reconcile`, `store`, `board`, `report`) with zero OpenMinion coupling.
- OpenMinion 0.1 integration (`presets`, `runtime`, `tools`, `extract`, `nudge`, `ask`, `memory_mirror`, `attribution`) plus zero-dependency editorial Web UI (`python -m promise_ledger ui`).
- 4-week synthetic corpus exercising `CONFLICT`, `OVERDUE`, `MOVED`, and `SILENT` flags plus B-F2 `"not found"` text.
- Verified end-to-end live run on `gemini` (`gemini-3.5-flash-lite`) saved under `examples/runs/gemini/`.
- Offline test suite (`pytest -q`: `29 passed, 4 xfailed` encoding all 4 novel upstream bugs; `ruff check`: `0` errors).
- Filed 4 novel upstream issues + `#1148` diagnostic comment on `openminion/openminion` (`#1208`, `#1209`, `#1210`, `#1211`, `#1148` comment), verified on `openminion==0.1.27` and `dev` HEAD `9240d6d`, plus two hardened minimal fix patches passing `20/20` upstream focused tests (awaiting maintainer issue acknowledgment before opening fix PRs).

## Pending Before Final Submission
- Publish the narrated 1080p live demo video to Public YouTube and add its URL to `README.md` and DoraHacks `#2418`.
- Submit on DoraHacks `#2418` referencing the public repository, `cortensor/community-projects` PR, and demo video before `2026-12-19 14:59 GMT+7`.
