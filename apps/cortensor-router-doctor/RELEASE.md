# Release Notes — `cortensor-router-doctor`

## v0.1.0 (2026-11-29) — Initial Hackathon #5 Release
- Added deterministic Cortensor Router & OpenMinion `agents.json` config auditor (`audit_openminion_config`) detecting inline secrets, missing `/api/v2/completions` paths, `timeout_seconds < precommit_timeout_seconds + transport_timeout_buffer_seconds`, empty `dedicated_session_ids`/`ephemeral_session_ids`, unsupported `agents.<id>.permission_mode`, and short gateway timeouts.
- Added Cortensor Router / OpenMinion log analyzer (`parse_router_logs`) with p50/p95 latency tracking and incident classification.
- Added live bounded HTTP endpoint probe (`probe_inference_endpoint`) for Ollama, Cortensor Portal (`/v1/models`), and Cortensor Router (`/api/v2/status`).
- Added workspace-confined write tool (`write_remediation_runbook`) protected by OpenMinion's `action_policy` and `approval_callback` gate (`deny` vs `allow_once`).
- Exercised 8 OpenMinion `0.1.24` SDK building blocks (`Agent`, `@tool`, `forced_tools`, `subagent`, Pydantic `output_type`, `Handoff`, `APIRuntime.submit_turn` streaming, `ProviderError`/`TurnTimeoutError`/`AgentOutputValidationError`, and `openminion doctor`).
- Documented 5 reproducible `openminion==0.1.24` Windows + Ollama SDK findings in `FINDINGS.md`, `BUILDING-BLOCKS.md`, and `WHAT-WE-LEARNED.md`.
