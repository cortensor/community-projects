# Release Notes: Release note agent

## v0.1.0 - 2026-12-13
- `recent_commits` and `changed_files`, both `READ_ONLY` and idempotent.
- `save_release_note`, classified as a write and `dangerous`, gated by
  `approval_callback`; a denied approval writes nothing.
- One session across the run, with `ProviderError` and `TurnTimeoutError` handled.
- `run.sh` picks OpenRouter when `OPENROUTER_API_KEY` is set, otherwise local Ollama.
- Demo video: approve path and deny path, 1:41.
