# Release

## [0.1.0]

Initial release of **Quorum** for Cortensor Hackathon #5 (OpenMinion 0.1 + Cortensor).

### Added

- **Consensus-Gated Issue Digest (`quorum digest`)**: Clusters open `openminion/openminion` issues, delegates analysis via OpenMinion `APIRuntime` + `Agent` + `subagent`/`Handoff`, and requires agreement across N independent miner votes (`/delegate` + `/validate` or distinct multi-model local fallbacks) before accepting any claim.
- **Disagreement Escalation & Approval Gate**: Automatically retries split votes once (`score < 0.67`), halts at OpenMinion's `allow_once` / `deny` approval gate, and publishes denied splits as **`UNVERIFIED`** with all dissenting miner outputs attached.
- **Explicit Outage Stand-ins (`FALLBACK` status) & Crash-Safe Resume (`quorum resume`)**: Catches `ProviderError` / `TurnTimeoutError`, stamps claims that used a stand-in `FALLBACK`, and checkpoints `plan.json` + `run.jsonl` so interrupted sessions resume without duplicate claims.
- **Deterministic Offline Replay (`quorum replay`) & Zero-Install Workbench (`docs/index.html`)**: Reproduces any recorded call offline and renders interactive miner tally rings, full prompt/request-ID inspector, and multi-model roster metadata.
- **SDK Verification & Upstream Fixes (`BUILDING_BLOCKS_TESTED.md`, `docs/UPSTREAM_ISSUE_AND_FIX.md`)**: 4 SDK findings (2 new; Finding 2 same function as #967; Finding 3 independently confirms openminion#872) in `openminion==0.1.26` (audited against `#1009–#1015` and `#1028`) with companion tests and a ready unified patch bundle (`docs/patches/openminion-0.1.26-fixes.patch`).
