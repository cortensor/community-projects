# Release notes

## 0.1.0 · 19 December 2026

MinionDoctor is the Cortensor Hackathon #5 entry. The project is published at https://github.com/mg-mg-mg/miniondoctor (commit `826e0ec`).

- `doctor.py diagnose` — snapshots an llmctl YAML, validates it with `openminion.modules.llm.config.load_config`, sends a baseline call through `LLMCTL.from_config(path).client(agent).complete(...)`, classifies the failure and (when allowed) retries from a temporary copy.
- `doctor.py agent` — runs the same probe as an OpenMinion `Agent` turn with a `@tool(min_scope="READ_ONLY")` `miniondoctor_probe` tool.
- Redacted JSON report: no headers, credentials, URL userinfo or queries.
- 98-second demo video: [docs/demo.mp4](docs/demo.mp4).
- 70 offline tests, no API key required.
- Independent read-only Codex audit: final score 93/100 PASS (nine earlier audits scored 84–89; every P0/P1 finding was fixed before the pass).
