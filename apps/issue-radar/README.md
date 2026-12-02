# Issue Radar

**A repeatable issue-triage and release-notes agent for OpenMinion maintainers, built on the OpenMinion 0.1 Python SDK.**

OpenMinion had 179 open issues on 2026-12-02. Every one of them needs the same
repetitive work: read it, decide what it is, how bad it is, which area it touches,
whether it is a duplicate, and what a kind maintainer would reply. Issue Radar does
that work in one bounded turn, writes the decisions to a local store, and produces a
report a maintainer can act on. Run it again tomorrow and it only looks at what
changed.

It also drafts release notes from merged pull requests, because that is the same
shape of work: read a list, understand intent, write something a human can publish.

```
                 ┌──────────────────────────────┐
 GitHub issues ─▶│ fetch + cache + snapshot     │  deterministic, read-only
                 └──────────────┬───────────────┘
                                ▼
                 ┌──────────────────────────────┐
                 │ SQLite memory                │  decision keyed by issue revision
                 │ (what is already triaged?)   │  → incremental runs, audit trail
                 └──────────────┬───────────────┘
                                ▼
                 ┌──────────────────────────────┐
                 │ OpenMinion Agent             │  briefs + TF-IDF duplicate candidates
                 │ one @tool: submit_triage     │  Pydantic-validated decisions
                 │ stable per-repo session      │  approval-gated label proposal
                 └──────────────┬───────────────┘
                                ▼
                 ┌──────────────────────────────┐
                 │ verify + fallback + report   │  every pending issue gets a decision,
                 └──────────────────────────────┘  model or explicit deterministic fallback
```

## Demo

A 1 minute 32 second screen recording of one real run on the free tier — the
command, the model turns (waits compressed and labelled), the report it wrote,
and the probe suite:

**https://check.amerb.com/issue-radar/demo.mp4** — the same recording is committed
in this folder as [`demo/issue-radar-demo.mp4`](demo/issue-radar-demo.mp4).

## What one run produces

- `artifacts/triage-<run>.md` — severity table, “needs attention” section with a
  suggested reply per P0/P1, duplicate candidates, and run statistics.
- `artifacts/triage-<run>.json` — the same decisions as machine-readable data,
  including the tool-call log.
- `artifacts/release-notes-<version>.md` — grouped notes drafted from merged PRs
  (same tool-validated pattern, `submit_release_notes`).
- Rows in `var/issue-radar.db` — durable memory that makes the next run incremental.

A real excerpt (issue numbers are real, text trimmed):

| # | Issue | Category | Sev | Area | Dup | Conf | Needs info |
|---|-------|----------|-----|------|-----|------|------------|
| #922 | config: a profile whose `name` differs from its key fails the first Agent.run | bug | P2 | config | — | 0.92 | no |

A full recorded run (triage, idempotent re-run, release notes, subagent audit) is in
[`docs/RUN_TRANSCRIPT.md`](docs/RUN_TRANSCRIPT.md); the artifacts it produced are in
[`examples/recorded/`](examples/recorded/).

## Quick start (no API key, no account)

The bundled path uses a free, credential-free OpenAI-compatible endpoint
(Pollinations) behind a small rate-limit proxy, so a judge can reproduce a real
model-backed run in one command:

```bash
python3.11 -m venv .venv
.venv/bin/pip install -e .
make demo            # proxy + triage of a real issue from examples/snapshot.json
```

`make demo` prints the report and leaves artifacts under `artifacts/`.
It takes about 4–6 minutes because the free tier allows one reply every 45 seconds
and caps a request at 16,000 characters; the proxy makes the rate limit safe
instead of fatal. On this tier one issue per turn is the ceiling — a two-issue
batch plus its tool result exceeds the cap. On Cortensor Portal or OpenAI the same
command with `--limit 8 --batch-size 5` works unchanged.

### Use Cortensor Portal or any OpenAI-compatible provider

```bash
cp config/agents.cortensor.example.json config/agents.json
export CORTENSOR_API_KEY=...
issue-radar --config config/agents.json triage --repo openminion/openminion --limit 8
```

Any OpenAI-compatible endpoint works (Cortensor Portal, OpenAI, Groq, a local
Ollama server). Point `providers.openai.base_url` at it and set `api_key_env`.
**Portal and Gemma4 were not available to this builder**; the Cortensor preset is
included so the integration can be verified by someone with access (see
`docs/BUILDING_BLOCKS_TESTED.md`, block 9).

## How the OpenMinion SDK is used

| Building block | Where | What it does here |
|---|---|---|
| `APIRuntime.from_config_path` | `agents.load_runtime` | one runtime reused by triage, release-notes, and the child auditor |
| `Agent(...)` + `run()` | `agents.py`, `workflow.py` | the triage and release turns |
| `@tool` / typed args | `tools.py`, `sdk_tools.py` | one triage tool and one release tool with nested Pydantic arguments, built on the SDK's `ToolDecl`/`ToolFamilySpec` contract because `@tool` cannot accept the injected `task_update` (P07); `@tool` itself is used for the approval-gated `propose_label` (`dangerous=True`) |
| `output_type=` | evaluated (probe P09) | `models.py` holds the typed contracts; the schema is never described to the model (#853) and an agent-id prefix breaks the JSON (#567), so the product validates at the tool boundary instead — see `docs/WHAT_WE_LEARNED.md` §5 |
| `forced_tools` | `agents.py` (evaluated, not used) | dropped in production because it shortlists the toolset to the one forced tool — see finding P08 |
| Sessions | `workflow.py` | stable `issue-radar:<repo>:triage` session, per-batch isolation |
| Memory | `store.py` + runtime memory | decisions survive restarts; issue revision keying |
| `subagent()` | `agents.duplicate_auditor` | bounded child agent with isolated context and typed output |
| `Handoff` | evaluated, not wired | upstream #774 makes the delegated run unbounded |
| Action policy / approvals | `config/agents.json` | `submit_triage` and `submit_release_notes` auto, `propose_label` requires a human |
| Diagnostics | `probes/run_probes.py` | posture, capabilities, tool inventory |

## Repeatable by design

- **Idempotent:** a decision is keyed by `(repo, issue, issue.updated_at)`. Unchanged
  issues are skipped with zero model calls; an edited issue is re-triaged.
- **Verified:** after each turn the workflow reconciles the batch with the store and
  retries missing issues once with a narrower prompt.
- **Never silently drops work:** if the model still returns nothing, a deterministic
  fallback decision is stored with `source=fallback`, confidence `0.15`, and a note in
  the report. The report never pretends a fallback was a model decision.
- **Offline-testable:** `pytest` covers signals, store, tools, and fallbacks without a
  model; `probes/` uses a mock provider to assert on the exact request OpenMinion sends.

## Safety

Issue Radar does **not** write to GitHub. `propose_label` only builds a reviewed
plan (`--apply`), and is the one tool marked `dangerous=True`, so the action policy
asks a human before it runs. The default run is read-only against public data.

## Repository layout

```
src/issue_radar/    workflow, agents, tools, store, signals, report, CLI
config/             agents.json (free-tier proxy) + Cortensor/OpenAI examples
demo/               the 1 min 32 s recording, committed for offline review
examples/           snapshot.json — 12 real issues + 8 merged PRs, captured 2026-12-02
probes/             deterministic SDK probes + mock provider
tests/              offline unit tests
tools/              rate-limit proxy for free tiers
docs/               BUILDING_BLOCKS_TESTED, WHAT_WE_LEARNED, DEMO_SCRIPT, PATCH_PROPOSAL
evidence/           raw probe output, provider-call logs, request dumps
STATUS.md           current state, next steps, known issues
RELEASE.md          version history
```

## Tests and probes

```bash
.venv/bin/pytest -q                       # 18 tests, no model needed (0.1.22 and 0.1.24)
PYTHONPATH=src:probes .venv/bin/python probes/run_probes.py   # 10 probes, ~10 s
```

## License

MIT. The snapshot in `examples/` is public GitHub data (issue text belongs to its
authors); it is included so the demo is reproducible without network access.
