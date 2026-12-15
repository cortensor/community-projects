# Release Notes — `cortensor-proof-auditor`

## `v0.1.0` (2026-12-16) — Cortensor Hackathon #5 Release

### Highlights

- **OpenMinion `0.1.27` Native Agent Workflow:** Built directly on `APIRuntime.from_config`, `OpenMinionConfig`, `AgentProfileConfig`, `Agent`, `@tool`, `action_policy`, and `SessionStore`.
- **Deterministic Security & Readiness Engine:** Scans Python/YAML/JSON/env workspaces for hardcoded secrets, `shell=True`, `eval`/`exec`, and non-local plain HTTP Cortensor endpoints, redacting all matched secret values before passing output to the LLM.
- **Explicit Permission Boundaries:** Read-only inspection tools (`scan_workspace_rules`, `inspect_project_manifest`) run without prompts while `write_audit_report` is marked `dangerous=True` and gated by `approval_callback`.
- **Zero-Cost Local Verification:** Verified end-to-end with `openminion==0.1.27` + local `ollama` (`qwen2.5:1.5b`) on Windows / Python 3.12, plus `pytest` automated tests.
- **Building-Block Findings:** Documented real OpenMinion `0.1.27` configuration, provider, and diagnostics findings in `docs/BUILDING_BLOCKS_TESTED.md` and `docs/WHAT_WE_LEARNED.md`.
