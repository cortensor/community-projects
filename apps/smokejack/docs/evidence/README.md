# Verified Evidence (OpenMinion `0.1.25`)

Redacted, reproducible outputs collected on **2026-12-09** against `openminion==0.1.25` (tag `v0.1.25`, commit `19ec40c`) using OpenRouter `xiaomi/mimo-v2.6-flash` for live `doctor` turns and zero model calls for `gate`:

- [`2026-12-09-0.1.25/gate-dry-run.txt`](2026-12-09-0.1.25/gate-dry-run.txt) — offline `smokejack gate --trust --dry-run` against the bundled stdio MCP server (`fixtures/mcp/tiny_server.py`) and `examples/agents.example.json`. Shows all 5 tools discovered via `MCPFleetManager.discover_tools()`, the allow/ask/deny classification, the two stricter disagreements (`run_shell`, `exec_task`), and the full `agents.json` patch diff.
- [`2026-12-09-0.1.25/doctor-report.md`](2026-12-09-0.1.25/doctor-report.md) and [`doctor-report.json`](2026-12-09-0.1.25/doctor-report.json) — full 9-step live `smokejack doctor --no-model` run on `openminion==0.1.25` (**6 passed, 3 failed**, 0 errors): `doctor_check_turn`, `quickstart`, `tool_agent` (fixed by our PR #514), `sessions`, `delegation_subagent`, and `error_handling_bad_key` all pass; `structured_output`, `delegation_handoff`, and `error_handling` fail deterministically with telemetry facts attached.
- [`2026-12-09-0.1.25/diagnosis-report.md`](2026-12-09-0.1.25/diagnosis-report.md) — live OpenMinion SDK diagnosis run (`--only delegation_handoff --diagnose delegation_handoff --yes`) on `openminion==0.1.25`. Uses `tool exposure: native`, runs 6 LLM calls in 36.8s, captures the handoff confirmation pause added by our merged PR #656, queries GitHub upstream issues automatically, deduplicates against `#284`, and suppresses a duplicate issue draft.

## Regenerate locally

Run `./scripts/reproduce.sh` (offline test suite + offline `gate` dry-run require no API key; pass `OPENROUTER_API_KEY` and `OPENMINION_SRC` to re-run live `doctor`).
