# PatchScout — Project Status

- **Status:** Working end-to-end (real model-backed execution verified)
- **Version:** `0.1.0`
- **License:** MIT
- **OpenMinion SDK:** `openminion==0.1.24`
- **Python:** `3.12.16`
- **Live Providers Tested:**
  - OpenAI (`gpt-4.1-mini`, native `openai` provider) — full 5-stage live execution
  - Google Gemini (`gemini-flash-lite-latest`, OpenAI-compatible preset) — cross-provider diagnostic comparison
- **Unit Tests:** `pytest -v` (`3/3` passing: deterministic read-only `@tool` suite, Pydantic v2 `TriageReport` validation, `approval_callback` deny & single-use `allow_once` gate)
- **Flight-Recorder UI:** Live static trace inspector (Vite 6 + React 19 + Tailwind CSS v4) published via GitHub Pages at `https://cecon123.github.io/patchscout/`

## Reproducibility Checklist

- [x] Installs cleanly via `pip install -e .` (`openminion==0.1.24`, `pydantic>=2.0`)
- [x] Generates reproducible 2-commit risky PR fixture via `python -m patchscout demo-fixture`
- [x] Passes `openminion --config examples/agents.openai.json doctor --check-turn`
- [x] Executes all 5 stages end-to-end and writes `examples/live-run/run-trace.json` + `examples/live-run/report.md`
- [x] Zero hardcoded secrets or API keys in repository (`api_key_env` environment references only)
- [x] Includes sanitized example configs for OpenAI, Gemini, and Cortensor Portal (`examples/agents.*.json`)
