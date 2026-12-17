# OpenMinion SDK workflow — how ReproMinion uses the runtime

_One-page explanation for reviewers._

## Flow

1. **CLI** `python -m reprominion reproduce <issue>` → `reprominion.cli`
2. **Intake** — `reprominion.github_issue` fetches title/body/labels/comments from the GitHub REST API
   (`tools` are READ_ONLY).
3. **Planner** — an OpenMinion `Agent` (instructions + `output_type=ReproPlan` Pydantic schema) turns
   the issue text into: package, version pin, minimal standalone Python script, pass/fail criteria.
   The turn runs with `on_delta` progress streaming; provider errors are classified and the
   configured fallback agent profile is tried.
4. **Sandbox** — `reprominion.sandbox` creates a per-issue working dir, a version-pinned venv (cached),
   scrubbed env, timeout, static checks, then executes the script and captures exit/stdout/stderr.
5. **Verdict** — `reprominion.verdict` matches captured criteria (exit code, markers, assertions)
   deterministically → `REPRODUCED` / `NOT_REPRODUCED` / `INCONCLUSIVE`. For `REPRODUCED`, a second
   fresh run verifies determinism.
6. **Retry loop** — up to `--max-attempts`: the same `session_id` continues with the failure logs so
   the planner can adjust the script.
7. **Report** — `reprominion.report` writes `repro.py`, `REPORT.md`, `verdict.json`, `run.log`.
8. **Publish** — `reprominion publish` composes a comment draft; a dangerous tool call is gated by
   the OpenMinion `approval_callback` (deny → no call; allow → dry-run only).

## SDK building blocks exercised (details in BUILDING_BLOCKS_TESTED.md)

| Block | Where |
|---|---|
| `Agent`, `@tool`, scopes, `forced_tools` | `reprominion/agents.py`, `tools.py` |
| Structured output (`output_type`) | `ReproPlan` in `reprominion/models.py` |
| Sessions (`session_id`, resume) | workflow retry loop |
| Memory (save/search recipes) | `reprominion/workflow.py`, `Skills`/memory steps |
| Skills (`issue-reproduction`) | `.agents/skills/issue-reproduction/SKILL.md`, `reprominion/skills.py` |
| Delegation (bounded verifier subagent) | determinism re-run |
| Approval callback | publish step (`approvals.py`) |
| Streaming / progress | `Agent.run_stream(on_delta=…)` captured to `run.log` |
| Provider errors + fallback | planner `ProviderError`/timeout → fallback profile |
| Diagnostics | `openminion doctor --check-turn --json` recorded in manifest |

## Code map
- `reprominion/cli.py` entry, args; `workflow.py` orchestrates phases; `models.py` schemas;
  `sandbox.py` isolation; `verdict.py` criteria matching; `report.py` outputs; `approvals.py`
  confirmation flow; `agents.py` profiles; `skills.py` skill install/admit; `runtime_info.py`
  doctor/model info; `github_issue.py` issue fetch.
