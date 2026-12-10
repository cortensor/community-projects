# Status — EnvLock Minion

- **Current version:** `0.1.0`
- **SDK version tested:** `openminion==0.1.25`
- **Model backend verified:** Local Ollama `qwen2.5:0.5b` (zero external API cost)
- **Status:** Working end-to-end (unit tests + live dry-run & apply model-backed runs verified)

## Roadmap
- Support multi-service monorepos (`.env.local`, `services/*/.env`).
- Add pre-commit hook mode (`envlock-minion scan --strict .`).
- Add optional Cortensor decentralized inference endpoint preset once exposed in OpenMinion setup.
