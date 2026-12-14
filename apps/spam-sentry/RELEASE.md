# Release Notes – Spam Sentry

## v0.1.0 – 2026-12-12
- Read-only bot-spam triage for GitHub issues and PRs on `openminion==0.1.26`.
- Deterministic signals (`spam_sentry/signals.py`); one `@tool(min_scope="READ_ONLY", idempotent=True)` tool; `Agent` with `forced_tools`.
- Retries up to 4 agent turns; falls back to the tool's own table if no turn is usable.
- Real-model runs on Ollama `qwen2.5:3b` (CPU) in `runs/`, including two 10-turn reliability batches.
- Tests with the credential-free `echo` provider; GitHub Actions CI.
- Website https://sentry.zerobots.network built from the files in `runs/`.
