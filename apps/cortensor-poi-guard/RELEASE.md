# Release History

## v0.1.0 (2026-12-13) — Cortensor Hackathon #5 Submission
- Initial release of **Cortensor Proof-of-Inference Guard (`cortensor-poi-guard`)** built on `openminion==0.1.26`.
- Added Byzantine-resilient Proof-of-Inference consensus engine with hybrid lexical/bigram/structural scoring and P50/P95 latency & cost telemetry.
- Integrated real `CortensorProvider` multi-session probing with off-chain URN retry recovery and session-pool failover telemetry.
- Implemented four `@openminion.tool` tools across `READ_ONLY`, `WRITE_SAFE`, and `dangerous=True` scopes gated by `action_policy` and `approval_callback`.
- Added bounded `ForensicSubagent` delegation via `openminion.subagent` and `openminion.Handoff`.
- Built interactive FastAPI Web Dashboard, Rich Typer CLI, embedded local Cortensor Router v2 simulator, reusable OpenMinion `SKILL.md`, automated `pytest` suite, and `SDK_FEEDBACK_REPORT.md` documenting 7 reproducible OpenMinion 0.1.26 findings.
