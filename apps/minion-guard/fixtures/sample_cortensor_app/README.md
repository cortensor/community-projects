# Sample Cortensor Community App (Synthetic Fixture)

This synthetic workspace contains deliberate configuration smells so `minion-guard audit` produces deterministic findings:
- Missing `STATUS.md` and `LICENSE`
- Unconfigured Cortensor `session_id: 1`
- Inline `api_key` instead of `api_key_env`
- `OPENMINION_DISABLE_SECURITY_POLICY=1` in `.env.sample`
