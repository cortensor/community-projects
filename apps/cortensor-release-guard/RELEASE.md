# Release History — Cortensor Release Guard

## v0.1.0 (2026-12-07)

Initial Cortensor Hackathon #5 release built on `openminion==0.1.25`:

- Implemented OpenMinion `APIRuntime` + `Agent[str, AuditReport]` release audit workflow (`src/release_guard/auditor.py`).
- Added differentiated `@openminion.tool` primitives: `READ_ONLY` (`list_repo_files`, `read_repo_file`, `inspect_python_symbols`, `inspect_cli_flags`) and `ActionPolicy`-gated `WRITE_SAFE` (`emit_release_seal`).
- Added pure-Python deterministic AST/file/CLI-flag/secret gatekeeper (`src/release_guard/verifier.py`) with 9 structured failure codes and replayable JSONL ledger (`audit_ledger.jsonl`).
- Added same-session `AgentOutputValidationError` structured-output repair turn for local Ollama models.
- Added secret-free config profiles for `echo`, `ollama`, `cortensor-portal`, and `cortensor-router` (`src/release_guard/config.py`).
- Added seeded release-drift example (`examples/sample_service/`), automated benchmark (`bench/run_benchmark.py`), test suite (`tests/test_release_guard.py`), and field findings (`OPENMINION_ALPHA_FINDINGS.md`, `WHAT_WE_LEARNED.md`).
