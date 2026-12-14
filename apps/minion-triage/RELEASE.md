# Release Notes — MinionTriage

## v0.1.0 (2026-11-25)
- Initial Cortensor Hackathon #5 release built on `openminion==0.1.24`.
- End-to-end repeatable GitHub Issue Triage, File Verification, Reproduction Checklist & Minimal `pytest`/`vitest` Test-Stub workflow.
- Full coverage of OpenMinion 0.1 primitives: `APIRuntime`, `Agent`, `@tool` (`READ_ONLY` + `WRITE_SAFE`), `forced_tools`, `Agent.run_stream()`, `subagent()`, `Handoff`, `approval_callback`, Pydantic `output_type`, `APIRuntime.submit_turn()`, SQLite session persistence, and runtime diagnostics.
- Provider-neutral configuration for Cortensor Portal, Cortensor Router, Gemini, OpenRouter, OpenAI, Ollama, plus deterministic `local-replay` server for offline verification.
- Documented 4 reproducible upstream OpenMinion 0.1.24 SDK findings with minimal pytest proofs and patch diffs in `UPSTREAM-SDK-FINDINGS.md`.
