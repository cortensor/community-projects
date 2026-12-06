# MinionProbe

**A probe suite for the [OpenMinion](https://github.com/openminion/openminion) Python SDK.** It runs one small, deterministic probe per building block (agent execution, models, tools, permissions, sessions, memory, skills, tasks, delegation, diagnostics) against real model providers and an offline fake provider. The output is a **provider × building-block matrix** with redacted evidence, plus **issue drafts written by an OpenMinion triage agent that a human reviews before anything is filed**.

Built for Cortensor Hackathon #5, for builders who want to know which OpenMinion features work on *their* provider before they build on them.

| | |
|---|---|
| Public repo | https://github.com/AliceMessi/minionprobe |
| Demo video (2:10) | https://youtu.be/5aBN0y6YQeA |
| DoraHacks BUIDL | https://dorahacks.io/build/50093 |
| OpenMinion | `openminion==0.1.25` (first runs on 0.1.8) |
| Notes | [Building Blocks Tested](BUILDING_BLOCKS_TESTED.md) · [What We Learned](WHAT_WE_LEARNED.md) · [Upstream reports and fix PRs](UPSTREAM_FIXES.md) |

## Impact

- **46 bug reports filed** on openminion/openminion, each with a reproduction; **43 closed as completed** after the maintainer's release verification.
- **59 PRs by us merged** into OpenMinion, each with regression tests, reviewed and approved by the maintainer. Full list: [UPSTREAM_FIXES.md](UPSTREAM_FIXES.md).
- **Re-run on `openminion==0.1.25` (6 Dec 2026): all 5 offline failures of the original run now PASS**, and `skill ingest` keeps the declared `skill_id`. The same probe code still fails on 0.1.8 ([`results/2026-12-06/`](results/2026-12-06/README.md)).

## The OpenMinion SDK workflow

```
python -m minionprobe run --providers local,groq,gemini
  ├─ per provider: isolated OpenMinion home     openminion --home-root .probe-home/<run>/<provider> setup --provider ... --no-chat
  │                                              (+ skill ingest / skill admit for the skills probe)
  ├─ APIRuntime.from_config_path(cfg, home_root=..., data_root=...)
  ├─ probes: Agent(runtime, agent_id, tools=[@tool ...], forced_tools, output_type, handoffs=[Handoff(...)])
  │          agent.run(msg, session_id=..., approval_callback=..., timeout_seconds=...), subagent(parent, ...)
  ├─ httpx recorder: host, model, tools offered, status, redacted errors, rate-limit headers, tokens
  └─ results/<date>/run-*.json + .md matrix
python -m minionprobe triage results/<date>/run-*.json
  └─ triage Agent: read-only @tool list_failures / get_failure / search_known_issues,
     SKILL.md rubric ingested into its own home, output_type=TriageReport,
     issue-writer subagent → drafts only (a human reviews and files by hand)
```

Every probe checks something deterministic: a nonce the model can only know from the tool or skill, a request count on the wire, a file on disk, or an exception type. Model wording alone is never the pass criterion. A probe stopped by a provider rate limit is reported as BLOCKED, never as PASS or FAIL.

## Setup and run

Python ≥ 3.11 and [uv](https://docs.astral.sh/uv/) (plain `pip` works too). From this folder:

```bash
uv venv -p 3.12 .venv
uv pip install --python .venv/bin/python -e ".[test]"        # Windows: .venv/Scripts/python.exe

# 1. offline: no keys, no network (local fake provider + CLI probes)
.venv/bin/python -m minionprobe run --providers local

# 2. real providers: keys are read from the environment only
export GROQ_API_KEY=...  GEMINI_API_KEY=...
.venv/bin/python -m minionprobe run --providers local,groq,gemini --blocks all

# 3. triage the failures with an OpenMinion agent (drafts only, nothing is filed)
.venv/bin/python -m minionprobe triage results/<date>/run-<id>.json --provider gemini

# tests (offline)
.venv/bin/python -m pytest -q
```

`python -m minionprobe list` lists every probe; `--blocks sessions,tools` and `--only decorated_tool` select a subset.

## Working example

The offline run on `openminion==0.1.25` (6 Dec 2026, [`results/2026-12-06/run-055712-508cc5.md`](results/2026-12-06/run-055712-508cc5.md)), next to the same probes on 0.1.8:

| Probe | What it checks | 0.1.8 | 0.1.25 |
|---|---|---|---|
| `diagnostics.home_isolation` | explicit `home_root`/`data_root` keep all state out of `~/.openminion` (#323) | FAIL | **PASS** |
| `sessions.followup_not_replayed` | a follow-up `Agent.run` on the same session reaches the model (#324) | FAIL | **PASS** |
| `models.session_agent_binding` | an explicit `agent_id` is never silently ignored on another agent's session (#325) | FAIL | **PASS** |
| `diagnostics.rate_limit_after_tool` | a 429 after a tool raises `ProviderError`, not reply text (#326) | FAIL | **PASS** |
| `tasks.cron_schedules` | `cron create --cron/--tz` works on Windows (#327) | FAIL | **PASS** |
| `diagnostics.provider_unreachable` | an unreachable provider raises `ProviderError` | PASS | **PASS** |

The original 21 Oct matrix with Groq, Gemini and Gemma 4 columns is in [`results/2026-10-21/MATRIX.md`](results/2026-10-21/MATRIX.md). The model-backed columns were not re-run on 0.1.25 (no provider key for that run).

## Building blocks tested

All ten: agent execution (`Agent.run`, `output_type`), models/providers (`setup --provider`, `agent_id` routing), tools (`@tool`, `forced_tools`), permissions (`dangerous=True` + `approval_callback`), sessions (`session_id` continuity and isolation), memory (cross-session recall), skills (`skill ingest/admit/list` + use in a turn), tasks (`cron create`, the `task.schedule` tool), delegation (`subagent`, `Handoff`), diagnostics (`ProviderError`, run stats vs wire, state isolation). Per-block results, what worked and what did not: [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md).

## What we learned

- **Silent failures were the main pattern**: completed runs that hid errors (session replay, 429 as text, closure judge replacing a grounded answer). After the fixes they fail loudly: typed errors before any provider call.
- **Hidden calls dominate cost**: a bare turn sent ~7.7K input tokens of default tool catalog, and `result.stats` counted 14 calls where 62 happened on 0.1.8; Groq's 8K TPM free tier blocked 7 of 12 probes with defaults.
- **Safe defaults move the API**: since 0.1.11 a `@tool` that declares no risk is confirmed before it runs; read-only tools must say `@tool(min_scope="READ_ONLY", idempotent=True)`.
- **LLM triage needs a human**: the triage agent agreed with the verified evidence on 12 of 24 failures, so every draft is re-run by hand before filing.

Full notes: [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md).

## Bug reports and fixes

The 7 original reports from the 21 Oct matrix are in [`issue-drafts/`](issue-drafts/README.md), filed as [#323](https://github.com/openminion/openminion/issues/323)–[#329](https://github.com/openminion/openminion/issues/329); all were fixed by our PRs ([#334](https://github.com/openminion/openminion/pull/334), [#335](https://github.com/openminion/openminion/pull/335), [#336](https://github.com/openminion/openminion/pull/336), [#338](https://github.com/openminion/openminion/pull/338), [#341](https://github.com/openminion/openminion/pull/341), [#337](https://github.com/openminion/openminion/pull/337)/[#343](https://github.com/openminion/openminion/pull/343)/[#351](https://github.com/openminion/openminion/pull/351), [#339](https://github.com/openminion/openminion/pull/339)). Every report → fix PR pair is in [UPSTREAM_FIXES.md](UPSTREAM_FIXES.md).

## Safety and privacy

- API keys are read from environment variables only; OpenMinion's `setup` stores the variable name, never the value.
- Everything written to `results/` goes through `minionprobe/redact.py` (key-shaped strings, literal key values from the environment, provider organization ids). Request headers are never read.
- MinionProbe never files issues, opens PRs or posts anything.
- The fake provider binds to `127.0.0.1` only.

## License and disclosure

This folder is MIT-licensed ([LICENSE](LICENSE)), as community-projects requires. The standalone repository https://github.com/AliceMessi/minionprobe is Apache-2.0. Runtime dependency: `openminion==0.1.25` (Apache-2.0). Built with an AI coding assistant (Claude Code), directed and reviewed by the author; every finding was reproduced on real runs.
