# Status

- **Current Version:** `v0.1.0`
- **Status:** Active — Cortensor Hackathon #5 Submission (`openminion==0.1.25`)
- **Verified Runtime:** Python `3.12.10`, `openminion==0.1.25`, Ollama `qwen2.5:3b` (local RTX 5060), Cortensor Router/Portal drop-in config validated.
- **Automated Tests:** `7/7` pytest unit tests passing (`pytest -v`).
- **Live Model-Backed Runs:** 3 end-to-end sample repo audits + 2 SDK edge-case repros recorded in `runs/`.
- **Known Limitations:**
  - Cortensor Portal hosted inference was not directly executed (optional for Hackathon #5 qualification); `configs/cortensor.json` is validated against `OpenMinionConfig.from_dict()` and ready for `CORTENSOR_API_KEY`.
  - On 3B local models, `tool_call_strategy: "native"` is recommended over `"hybrid"` to prevent repeated tool loops.
