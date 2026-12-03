# Project Status — CortensorSentinel (`cortensor-sentinel-minion`)

- **Current Version**: `v1.0.0`
- **Status**: `Active` (Cortensor Hackathon #5 Submission)
- **OpenMinion SDK Tested**: `openminion==0.1.25`
- **Upstream Contribution**:
  - Issue: https://github.com/openminion/openminion/issues/973
  - Fix PR: https://github.com/openminion/openminion/pull/974

## Completed Capabilities
- Live JSON-RPC & Cortensor Router `/v1/models` health probing (`@tool(min_scope="READ_ONLY", idempotent=True)`) with canonical SHA-256 evidence digests.
- SQLite telemetry & incident audit ledger (`SentinelStore`) with multi-turn session follow-up Q&A (`stable_session_id`).
- Human-in-the-loop failover staging (`@tool(dangerous=True)`) gated by OpenMinion `PolicyCtl` and `approval_callback`.
- Bounded `subagent()` independent SRE remediation review (`parent_transcript_inherited=False`, `implicit_memory_write=False`).
- 6-probe deterministic OpenMinion `0.1.25` SDK verification suite (`probes/run_probes.py`) + FastAPI & zero-install static web workbench.

## Known Limits & Roadmap
- Compact 1.5B local GGUF models occasionally probe only the first target per turn before summarizing; `SentinelOrchestrator` transparently reconciles unprobed targets deterministically and records exact `AgentRunResult.stats` per turn.
- Next milestone (`v1.1.0`): Cortensor Router session quorum comparison across multiple miner nodes when Mainnet Full Alpha router slots open.
