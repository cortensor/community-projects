# Project Status – Smokejack

**Maintainer:** @0xmago77
**Current Version:** v0.1.0 (updated 2026-12-09)
**Status:** Active (Cortensor Hackathon #5 submission)

## Current State

- Two working CLI commands on `openminion==0.1.25`:
  - `smokejack gate`: discovers MCP tools via `MCPFleetManager.discover_tools()`, classifies allow/ask/deny with OpenMinion posture disagreement reporting, and patches `agents.json` with backup + OpenMinion config parse-back validation (offline, ~2s, no API key).
  - `smokejack doctor`: runs documented OpenMinion examples in isolated temporary homes, checks deterministic exit/regex/SQLite telemetry assertions, triages known issues vs regressions, and runs an OpenMinion SDK diagnosis agent with GitHub upstream deduplication and an approval-gated issue drafter.
- Verified on `openminion==0.1.25` (2026-12-09): `142/142` offline tests pass, `smokejack gate` dry-run passes, live `smokejack doctor` passes `6/9` official examples, and live diagnosis deduplicates `#284` in `36.8s` using `tool exposure: native`.
- Upstream impact on `openminion/openminion`: **11 issues filed** (10 confirmed and fixed upstream), **3 fix PRs merged** (`#514`, `#656`, `#728`), and **1 open CI-green PR** (`#921`).

## Next Steps

- Re-run `delegation_handoff` once `#526` (`status:awaiting-release`) lands in a PyPI release.
- Add Cortensor Portal / Router provider profile once hosted access is enabled.
