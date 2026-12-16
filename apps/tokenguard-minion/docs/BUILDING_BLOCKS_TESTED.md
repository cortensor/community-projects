# Building Blocks Tested — TokenGuard Minion

Tested with **openminion 0.1.21** (PyPI) on Python 3.12, 2026-11-15.

- Custom `@tool` functions (READ_ONLY scope, idempotent) — GoPlus, honeypot.is, DexScreener, local verdict-memory lookup; structured dict outputs with `retrieved_at`
- Dangerous tool + `approval_callback` (ask / auto-yes / auto-no) + `forced_tools`
- `output_type` structured outputs + `AgentOutputValidationError` recovery (forensic raw-reply capture, extraction, formatter-agent fallback)
- `subagent()` delegation (bounded brief-writer) with output sanity checks + deterministic local fallback
- Session continuity + local agent memory
- Provider presets and a custom OpenAI-compatible endpoint
- Typed error handling (`ProviderError` / `TurnTimeoutError`) with retry/backoff
- `openminion doctor`
- Offline unit tests for the API parsers (12/12 OK)
