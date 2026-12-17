# Release Brief Agent — OpenMinion × Cortensor Hackathon #5

A small, repeatable release-assistant agent built on the **OpenMinion 0.1
Python SDK** (`openminion==0.1.25`). Feed it `git log --oneline` output; it
produces a human release brief (headline, grouped changes, risk/upgrade
notes) plus an exact Markdown changelog.

## Why this workflow

Changelog drafting is a real, weekly builder chore, and it splits cleanly:
parsing/grouping/counting must be **exact** (deterministic Python tools),
while the headline and risk narrative benefit from a **model**. That split is
the point of the demo — the model narrates, it never invents commits.

## Architecture

```
commits.txt ──► OpenMinion Agent (session, forced tool, timeout)
                  │  @tool summarize_commits_tool  (READ_ONLY, idempotent)
                  ▼
                src/tools.py  parse → group → JSON summary (pure Python)
                  │
                  ▼
                model writes brief ──► + deterministic changelog appended
```

SDK surface used: `Agent` context manager, `@tool(min_scope, idempotent)`,
`forced_tools`, explicit `session_id`, `run(timeout_seconds=...)`,
`result.text` / `result.session_id`, `ProviderError`, `TurnTimeoutError`.

## Setup

```bash
python3.11 -m venv .venv && source .venv/bin/activate
python -m pip install -r requirements.txt   # openminion==0.1.25
# reproducible exact pins: pip install -r requirements.lock
openminion setup --no-chat                  # configure a real, tool-capable provider
openminion doctor --check-turn              # verify the provider turn works
```

> The echo provider (`openminion config init --provider echo`) only checks
> wiring — it does not call a model and is **not** a valid demo run.

## Run

```bash
python src/agent.py --input examples/commits.txt --version v0.2.0 --out brief.md
# session-id defaults to a unique id per run; pass --session-id to pin one
```

## Tests (no provider needed)

```bash
python -m unittest discover -s tests -v
```

The deterministic tools are dependency-free and fully unit-tested; only the
narrative step needs a model.

## Notes for judges

- [Building Blocks Tested](docs/BUILDING-BLOCKS-TESTED.md)
- [What We Learned](docs/WHAT-WE-LEARNED.md)
- Demo video: [docs/demo/release-brief-agent-demo.mp4](docs/demo/release-brief-agent-demo.mp4) (2:48, real run output)
- SDK workflow: [docs/SDK_WORKFLOW.md](docs/SDK_WORKFLOW.md)
- Example real run output: [examples/brief-v0.2.0.md](examples/brief-v0.2.0.md) (model-backed, 2026-12-12)

## License

[MIT](LICENSE)
