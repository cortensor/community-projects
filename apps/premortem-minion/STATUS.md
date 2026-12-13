# Project Status — PreMortemMinion

- **Status:** `MVP Complete / Hackathon #5 Ready`
- **Version:** `0.1.0`
- **OpenMinion SDK Verified Against:** `openminion==0.1.26`
- **Last Updated:** 2026-12-13

## Completed Milestones
- [x] Full OpenMinion 0.1.26 SDK integration (`Agent`, `@tool`, `APIRuntime`, `MemoryBundle`, `subagent`, `approval_callback`)
- [x] Built-in PulsePay demo microservice (`127.0.0.1`-only + in-process fallback) with 4 reproducible bugs
- [x] Fail-closed `ApprovalGate`, sandbox path guard, SSRF loopback guard, `ast.parse` pre-write validation, and secret redactor
- [x] Deterministic offline provider (`--provider deterministic`) + live provider config support (`cortensor`, `openai`, `openrouter`, `anthropic`, `ollama`)
- [x] Automated `PREMORTEM_REPORT.md` & `SDK_STRESS_DOSSIER.json` generation
- [x] Comprehensive `pytest` suite (`test_security.py`, `test_demo_target.py`, `test_swarm_e2e.py`)

## Known Limitations
- Multi-file cross-module patch planning for live LLM providers is optimized for single-directory Python HTTP services.
- In restricted network sandboxes where loopback `connect()` is blocked by OS policy, `ChaosWorkspaceContext` falls back automatically (`--transport auto`) to `httpx.MockTransport` over the same `PulsePayApp` request handler.
- OpenMinion 0.1.26 `Handoff` / shared-runtime `subagent` nesting caveats require sequential execution of `ReVerifyBreakerSubagent` right after `SurgeonMinion` releases `temporary_registration_scope` (documented in `SDK_FINDINGS.md`).

