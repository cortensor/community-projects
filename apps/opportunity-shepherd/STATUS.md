# Project Status – Opportunity Shepherd

**Maintainer:** @magnesium037-dev  
**Current Version:** v0.1.0  
**Status:** Hackathon submission ready

## Current state

- Core CLI implemented.
- Feed loader, deterministic snapshot diff, and approved action queue implemented.
- Four unit tests for deterministic diff behavior and tolerant report-schema validation pass.
- OpenMinion/Ollama environment validated with `openminion doctor --check-turn` (`ok=23`, `warn=3`, `fail=0` in the development environment).
- Four-stage OpenMinion pipeline implemented: evidence tools, persistent memory analysis, approval-gated action queue, typed formatter.
- Two-process model-backed demo validated end-to-end with qwen2.5:7b on a Colab Pro Tesla T4 runtime: the second process resumed the thread, detected the expected delta, queued an approved action, emitted validated formatter JSON, and exited successfully. The committed artifacts come from that cloud GPU run.
- Sample report/queue artifacts and a short demo video are committed under `demo/`.

## Next steps

- Add the DoraHacks BUIDL link after submission.
- Add optional live adapters for TaskMarket, LaborX, Reddit, and Superteam once their APIs/auth constraints are stable.

## Known issues

- Small local models can still drift from strict JSON instructions; the report schema accepts both canonical snake_case and observed camelCase aliases. qwen2.5:3b is the validated demo floor; qwen2.5:7b is semantically stronger and is practical on a T4 GPU.
- Session recall requires explicitly persisting and passing `thread_id`; `session_id` alone is not enough.
- The upstream closure judge can intermittently invalidate act-lane final text after tool execution; see `WHAT_WE_LEARNED.md`.
- The demo auto-approval flag exists only to make unattended recording possible; omit it for interactive approval.
