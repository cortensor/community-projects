# Project Status

- **Project:** Promise Ledger (`promise-ledger`)
- **Version:** `0.1.0`
- **Status:** Hardened v2 offline & live Gemini-verified product (`4 open / 1 closed`, `4 active == 4 open` handover) with zero-dependency security-hardened Web UI (`promise-ledger ui`), filed upstream issues (`#1208`-`#1211`, `#1148` comment), and upstream fix patches verified on `openminion` `dev`
- **Target Runtime:** `openminion==0.1.27` on Python 3.11+ (verified on Python 3.14.7, Windows 10 Pro `10.0.19045`)

## Completed
- Hardened pure core pipeline (`dates`, `spans`, `notes`, `grounding`, `reconcile`, `store`, `board`, `report`) with character-span grounding, date-candidate anti-bait parsing, SQLite OCC + SHA-256 hash-chain verification (`verify_chain()`), and zero OpenMinion coupling.
- OpenMinion 0.1 integration (`presets`, `runtime`, `tools`, `extract`, `envelope`, `nudge`, `ask`, `memory_mirror`, `attribution`) plus zero-dependency operational Web UI (`web_api.py`, `jobs.py`, `web.py`: Register + Grounding Gate + Memory Diagnostics, `ApprovalBroker` with `args_sha256` binding, CSRF/Host/Origin/CSP middleware).
- 4-week synthetic corpus exercising `CONFLICT`, `OVERDUE`, `MOVED`, and `SILENT` flags plus `"not found"` text exercising `openminion#1210`.
- Verified fresh end-to-end live run on `gemini` (`gemini-3.5-flash-lite`) achieving `4 open / 1 closed` parity with the offline golden baseline (`open_count=4`, `handover 4 == 4`, `4/4 consistent` attribution) saved under `examples/runs/gemini/`.
- Published narrated 1080p live demo video (`3:54`) to Public YouTube: https://youtu.be/n1dNXR4Iph8.
- Full offline & HTTP test suite (`pytest -q`: `48 passed, 4 xfailed` encoding all 4 novel upstream bugs; `ruff check`: `0` errors; byte-exact golden output match).
- Filed 4 novel upstream issues + `#1148` diagnostic comment on `openminion/openminion` (`#1208`, `#1209`, `#1210`, `#1211`, `#1148` comment), verified on `openminion==0.1.27` and `dev` HEAD `9240d6d`, plus two hardened minimal fix patches passing `20/20` upstream focused tests (awaiting maintainer issue acknowledgment before opening fix PRs).

## Submission Status
- Submitted to **Cortensor Hackathon #5** (DoraHacks `#2418`): https://dorahacks.io/build/54991
- Community Projects PR: https://github.com/cortensor/community-projects/pull/225
- Public Demo Video (`1080p`, `3:54`): https://youtu.be/n1dNXR4Iph8
