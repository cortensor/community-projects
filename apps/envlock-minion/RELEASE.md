# Release Notes — EnvLock Minion

## v0.1.0 (2026-12-10)
- Initial Cortensor Hackathon #5 release built on `openminion==0.1.25`.
- Added deterministic `.env` / `.env.example` / `.gitignore` secret & drift scanner (`scanner.py`).
- Added OpenMinion `Agent` workflow with `@tool` (`READ_ONLY` + `WORKSPACE_WRITE` `dangerous=True`), `forced_tools`, `approval_callback` write gate, and `session_id` continuity/isolation check (`agent.py`).
- Added CLI (`envlock-minion scan` and `envlock-minion audit [--apply] [--check-sessions] [--save-evidence]`).
- Captured real Ollama `qwen2.5:0.5b` live run evidence bundles and OpenMinion 0.1.25 SDK field report.
