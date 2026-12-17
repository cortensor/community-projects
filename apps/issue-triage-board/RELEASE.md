# Release v0.1.0 – 2026‑12‑14

## New Features
- Deterministic pre‑analysis (age, stale detection, duplicate title detection).
- Per‑issue OpenMinion Agent turn with pydantic‑validated structured output.
- JSON memory diff tracking across runs.
- Deterministic markdown report rendering.
- Dangerous `save_report` tool gated by an approval callback.
- Offline fixture support (`--fixture`) and live GitHub repo mode (`--repo`).

## Improvements
- Increased default turn timeout to 240 seconds via `timeout_seconds` parameter.
- Added retry logic for malformed structured output (`task_update` leakage).
- Implemented `--dry-run` mode that runs only the heuristic classifier (no model calls).

## Bug Fixes
- Fixed `NO_PROXY` parsing issue with bracketed IPv6 addresses.
- Resolved closure‑judge failures on free providers by enforcing per‑issue turns.
- Corrected approval callback placement (must be passed to `Agent.run`).

## Known Limitations
- Free provider latency can be high; total runtime scales linearly with issue count.
- `fetch_issues` tool may fail on free tiers; optional via `--tools-proof`.
- No support for Cortensor Portal (no access during hackathon).

## Contributors
- @JUNNN26 (owner, primary developer)
