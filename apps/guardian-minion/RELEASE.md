# Guardian Minion — Release notes

## v0.1.0 — 2026-11-28
- Initial release for Cortensor Hackathon #5.
- Inbox & calendar agent on OpenMinion 0.1 (`openminion==0.1.24`):
  firewall-scanned untrusted content, model proposes a plan, deterministic
  rule planner validates, human approves irreversible actions.
- Local mock outbox (no real email), JSONL trace of every step.
- 48/48 tests passing; judge path `./run.sh` (Python 3.11+, $0, zero keys).
- Building-block findings in `docs/BUILDING-BLOCKS.md`, lessons in
  `docs/WHAT-WE-LEARNED.md`.
