# DriftGuard Status

**Version:** v0.1.0  
**Status:** Active (Cortensor Hackathon #5 Submission)  
**SDK:** OpenMinion `0.1.26`  
**License:** Apache-2.0

## Current Capabilities
- Deterministic Markdown claim extraction (`cli_command`, `python_import`, `repo_path`) with placeholder filtering.
- Read-only ground-truth `@tool` verifiers (`--help` introspection, Python AST exports, path sandbox).
- OpenMinion `0.1.26` multi-role orchestration (`DriftCoordinator`, `EvidenceVerifier` subagent, `PatchDrafter` handoff, `approval_callback` safety gate, `MemoryBundle`, `run_stream` telemetry).
- Interactive matte slate-charcoal TUI (`driftguard`) + 96-column Rich CLI (`driftguard demo`, `driftguard audit`, `driftguard blocks`).

## Verified Checks
- `pytest tests -v`: `23/23` passing locally (domain, tools, SDK `#1116` repro, memory, policy, CLI, Textual TUI).
- Live model demo & `--resume`: verified (`5`–`7` LLM calls, `25`–`27` stream events, exit code `0`).
- Live dogfooding against `openminion/openminion`: `138` claims scanned, `2` real stale paths flagged.
- Self-audit on `README.md`: `0` drifts found.
