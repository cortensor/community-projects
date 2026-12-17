# Building Blocks Tested — TokenGuard Minion

Tested with **openminion 0.1.21** on Python 3.12. Live runs 2026-11-15
(provider matrix in `SDK_FEEDBACK.md` in the source repo); offline suite
re-verified against the shipped code: **16/16 OK**.

Code map in this folder: `tokenguard/tools.py` (the four `@tool` functions
and pure `parse_*` helpers), `tokenguard/agent.py` (assessor / recovery /
brief-writer / publisher pipeline and the approval policy),
`tokenguard/cli.py` (arguments, artifacts, exit codes), `tests/` (offline
suite). Runnable check with no provider key:
`.venv/bin/python -m unittest discover -s tests -v`.

- Custom `@tool` functions (READ_ONLY scope, idempotent) — GoPlus, honeypot.is, DexScreener, local verdict-memory lookup; structured dict outputs with `retrieved_at`
- Dangerous tool + `approval_callback` (ask / auto-yes / auto-no): the callback accepts the runtime's four-argument invocation (`tool_name, args, approval_id, policy_facts`), denies any tool other than `save_brief`, and denies on EOF when prompting. Tested offline through the SDK's real runtime invoker (`invoke_inline_approval_callback`) in yes/no modes, plus ask mode prompt/deny/EOF and unexpected-tool denial
- `forced_tools`: set on the publisher, but treated as advisory — the brief write's side effect is verified after the run, and a local write is performed only when the operator pre-approved (`--auto-approve yes`), recorded in diagnostics as `local-write`
- `output_type` structured outputs + `AgentOutputValidationError` recovery, in order: forensic raw-reply capture → local normalizing extraction (`extracted`) → tool-less formatter `Agent` (`formatter`, `formatter-extracted`) → deterministic harvester over either raw reply (`harvest`, JSON-drift and prose-headline shapes)
- `subagent()` delegation (bounded brief-writer) with output sanity checks, one retry, and a deterministic local renderer fallback (`local-fallback`)
- Session continuity (`session_id`) + local agent memory (`previous_verdict` tool over `state/verdicts.json`, created at runtime)
- Provider presets and a custom OpenAI-compatible endpoint, configured through `agents.json` (live-tested 2026-11-15; provider matrix in the source repo's `SDK_FEEDBACK.md`)
- Typed error handling (`ProviderError` / `TurnTimeoutError`) with bounded retry/backoff per stage; clean CLI exit codes — `0` ok, `1` provider failure and missing agent configuration (setup hints, no traceback), `2` unrecoverable model output, `3` turn timeout (argparse usage errors also exit 2; an unknown chain exits 1)
- `openminion doctor` (invoked by `scripts/setup.sh` once an agent is configured)
- Offline unit tests: **16/16 OK** — 12 parser + report-recovery tests (`tests/test_parsing.py`) and 4 SDK-contract tests (`tests/test_agent_contracts.py`: approval-callback arity through the real runtime invoker, ask mode prompting, unexpected-tool denial, CLI missing-config exit)
- Scope of that count: offline tests cover parsers, report recovery, and the SDK approval/CLI contract with no provider key. They do not re-run live providers — live behavior was tested 2026-11-15 and remains provider/model-dependent (see `docs/WHAT_WE_LEARNED.md`)
