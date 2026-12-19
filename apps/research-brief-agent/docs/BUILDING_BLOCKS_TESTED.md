# Building Blocks Tested — Research Brief Agent

Exercised (full log with reproduction steps in `FEEDBACK-full.md`):

- [x] SDK installation from PyPI (`openminion==0.1.22`)
- [x] CLI surface (`openminion version`, `setup --list-providers`, `--help`)
- [x] Provider configuration model (`.openminion/agents.json`, Gemini preset)
- [x] `openminion setup --no-chat --provider gemini --check-provider`
- [x] `openminion doctor --check-turn` (24 OK / 3 warn / 0 fail, real turn smoke)
- [x] Agent execution — two composed model-backed runs
- [x] Decorated tools with permission metadata (`min_scope`, `idempotent`)
- [x] `forced_tools`
- [x] Sessions (explicit ID per stage)
- [x] Typed output (`output_type` + Pydantic), `AgentOutputValidationError`
- [x] Error surfaces (`ProviderError` exercised via misconfiguration)

Not yet exercised: memory, skills, tasks, delegation, Portal/Cortensor
models (optional for this entry's workflow; Portal access was not available
to this solo entry, so the demo run uses the documented Gemini preset path —
Portal is optional for qualification per the hackathon page).

Evidence: the source repository keeps the first successful run plus three
preserved failed attempts under `evidence/`, and the 16 Dec 2026 demo run
(5/5 findings SUPPORTED) under `evidence/demo-20261216/`.
