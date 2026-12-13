# Issue Radar

**A repeatable issue-triage and release-notes agent for OpenMinion maintainers, built on the OpenMinion 0.1 Python SDK.**

**Application pin: `openminion` 0.1.22** (the range in `pyproject.toml` is `>=0.1.22,<0.2`);
additionally checked: 0.1.24, 0.1.25 and 0.1.26 (0.1.26 last re-run 2026-12-13). The 23
offline tests pass on all four, on Python 3.12 (and 3.11), and the probe suite names the
release it ran on and records which findings were fixed upstream
(`evidence/probes/versions/`). `evidence/verification/manifest.json` holds the versions,
commands and hashes behind this README.

## Verify it in three steps (no API key, ~2 minutes)

```bash
git clone https://github.com/hhddyhiid/issue-radar && cd issue-radar
python3.12 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q                                   # 23 tests, no model, no network
PYTHONPATH=src:probes .venv/bin/python probes/run_probes.py   # 10 SDK probes, ~10 s
```

The third command prints a verdict per building block and writes
`evidence/probes/probes.{json,md}`.

Two demos, both real runs of the same code:

| Command | What it proves | Takes |
|---|---|---|
| `make demo-offline` | the whole pipeline — briefs, typed tool, store, report — against a scripted model and `examples/snapshot.json`; no network, no key | ~10 s |
| `make demo` | the same pipeline with a real model on the credential-free free tier | 4–6 min |

The 1 min 32 s recording below is the second one.

### What the probes returned (re-verified 2026-12-03)

| Probe | Building block | 0.1.22 | 0.1.24 | 0.1.25 | 0.1.26 |
|---|---|---|---|---|---|
| P01 | diagnostics | pass | pass | pass | pass |
| P02 | `default_channel` in warn mode | **bug** | **bug** | pass (fixed, PR #864) | pass |
| P03 | session bound to empty channel | **bug** | **bug** | pass (fixed) | pass |
| P04 | two `@tool`s, one name | **bug** | **bug** | **bug** (#918) | **bug** |
| P05 | `forced_tools` accepts unknown names | rough | rough | rough | rough |
| P06 | nested Pydantic schemas | pass | pass | pass | pass |
| P07 | `task_update` contract stated three ways | rough | rough | rough | rough |
| P08 | `forced_tools` narrows the entry request | rough | rough | rough | rough |
| P09 | `output_type` schema not sent | **bug** | **bug** | **bug** (#853) | **bug** |
| P10 | invalid `task_update` discards the call | **bug** | **bug** | **bug** (#719) | **bug** |

Five confirmed-bug verdicts on 0.1.22/0.1.24; **three still reproduce on 0.1.25**,
because P02 and P03 were fixed there — and on **0.1.26** (re-run 2026-12-11, results in
`evidence/probes/versions/0.1.26/`) the same three reproduce and the same 23 tests pass. Each probe says what it measures and which
release it ran on — `evidence/probes/versions/` holds one result set per release.

The one that costs a real call is **P10**: an optional `task_update` the model
volunteers but fills imperfectly (a partial `start`, a quote that does not match the
latest message) makes the runtime answer *“I could not safely update the task
conditions”* and throw away a correct tool call. Measured three ways (omitted → tool
ran, valid → tool ran, invalid → dropped) on all three releases.

## Demo

A 1 minute 32 second recording of one real free-tier run — the command, the model
turns (long waits compressed and labelled on screen), the report it wrote, and the
probe suite. It is rendered frame by frame from that run's timestamped log, not
captured from a desktop; `docs/DEMO_VIDEO.md` says exactly how:

**https://check.amerb.com/issue-radar/demo.mp4** — the same recording is committed
in this folder as [`demo/issue-radar-demo.mp4`](demo/issue-radar-demo.mp4).

![A frame from the demo: the triage report the recorded run wrote](docs/img/report-frame.png)

*A frame from 0:55 of that recording: the report the run wrote, read straight out of
`artifacts/triage-e7197432f859.md`.*

## Was the decision right? (the part most submissions skip)

`docs/OUTCOME_EVALUATION.md` compares what Issue Radar decided against a hand-written
reference for the same issue text (`examples/reference-decisions.json`), with the
comparison tool committed:

```bash
PYTHONPATH=src python3 tools/evaluate_recorded_run.py evidence/outcome/audit-decisions.json
```

What it found, in short: **3 of 12 issues compared, 1 model decision, 2 fallbacks.** The one model
decision (#922) agrees on category, area, duplicate and needs-info and differs only on severity
(the agent P1, the reference P2, both defensible and both printed with their reason). The two
fallbacks were caused by the free tier's 16,000-character cap, not by the agent — and the artifact
says `source=fallback` so a reader is never shown one as an opinion. We do not claim accuracy
beyond that, and the file says so.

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
python3.12 -m venv .venv
.venv/bin/pip install -e .
make demo            # proxy + triage of a real issue from examples/snapshot.json
```

`make demo` prints the report and leaves artifacts under `artifacts/`.
It takes about 4–6 minutes because the free tier allows one reply every 45 seconds
and caps a request at 16,000 characters; the proxy makes the rate limit safe
instead of fatal. On this tier one issue per turn is the measured operating limit for this toolset and
snapshot — a two-issue batch plus its tool result exceeds the cap. On a provider without
that cap the intended command is `--limit 8 --batch-size 5`; that configuration has not
been run here, so treat it as the design, not a result.

### Use Cortensor Portal or any OpenAI-compatible provider

```bash
cp config/agents.cortensor.example.json config/agents.json
export CORTENSOR_API_KEY=...
issue-radar --config config/agents.json triage --repo openminion/openminion --limit 8
```

The only provider this builder could test end to end is the credential-free
Pollinations endpoint behind the local proxy. Presets for **Cortensor Portal**,
OpenAI, Groq and a local Ollama server are supplied, and they are labelled as
untested here rather than described as working: point `providers.openai.base_url`
at the endpoint and set `api_key_env`. **Portal and Gemma4 were not available to
this builder** (see `docs/BUILDING_BLOCKS_TESTED.md`, block 9).

## How the OpenMinion SDK is used

| Building block | Where | What it does here |
|---|---|---|
| `APIRuntime.from_config_path` | `agents.load_runtime` | one runtime reused by triage, release-notes, and the child auditor |
| `Agent(...)` + `run()` | `agents.py`, `workflow.py` | the triage and release turns |
| `@tool` / typed args | `tools.py`, `sdk_tools.py` | one triage tool and one release tool with nested Pydantic arguments; `@tool` itself is used for the approval-gated `propose_label` (`dangerous=True`). `sdk_tools.permissive_tool` builds the same `ToolDecl`/`ToolFamilySpec` and strips runtime control keys as defence in depth |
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
- **Does not drop an issue silently:** if a batched turn returns nothing, the workflow
  retries once, and if the model still returns nothing a deterministic fallback decision is
  stored with `source=fallback`, confidence `0.15`, and a note in the report. That covers
  the paths this workflow handles (a completed batch with missing decisions, and a failed
  batch); it is not a guarantee against every way a run can end. The report never pretends
  a fallback was a model decision.
- **Offline-testable:** `pytest` covers signals, store, tools, and fallbacks without a
  model; `probes/` uses a mock provider to assert on the exact request OpenMinion sends.

## Safety

Issue Radar does **not** write to GitHub. `propose_label` only builds a reviewed
plan (`--apply`), and is the one tool marked `dangerous=True`, so the action policy
asks a human before it runs. The default run is read-only against public data.
Issue text is untrusted input that the model reads, so the boundary is about actions:
no tool in this project posts, labels, closes or writes back to GitHub, so a successful
prompt injection cannot make the agent act on GitHub. It can still influence what is
written locally — a stored decision, a suggested reply, a report file — and those local
writes are the SQLite store, the `artifacts/` report pair and, only with `--apply`, a
reviewed label plan. The full boundary —
inputs, tools, secrets, network, logging, and the residual risk — is in
[`docs/SECURITY.md`](docs/SECURITY.md).

## Submission checklist → where it is

| The hackathon asks for | Where |
|---|---|
| Public repo, setup and run instructions | this README, "Verify it in three steps" |
| A short explanation of the OpenMinion workflow | "How the OpenMinion SDK is used" + `docs/RUN_TRANSCRIPT.md` |
| One working example and a 1–5 minute demo | `make demo-offline`, `make demo`, the 1:32 recording |
| A Building Blocks Tested note | [`docs/BUILDING_BLOCKS_TESTED.md`](docs/BUILDING_BLOCKS_TESTED.md) |
| A What We Learned note with actionable feedback | [`docs/WHAT_WE_LEARNED.md`](docs/WHAT_WE_LEARNED.md) |
| A bug report with steps, expected and actual | probes P02–P10 + [`docs/PATCH_PROPOSAL.md`](docs/PATCH_PROPOSAL.md) |
| Safe evidence | `evidence/` — probe results per release, provider calls, request dumps |
| The decision quality | [`docs/OUTCOME_EVALUATION.md`](docs/OUTCOME_EVALUATION.md) |
| A builder's shortcut | [`docs/BUILDER_QUICKSTART.md`](docs/BUILDER_QUICKSTART.md) |

## Repository layout

```
src/issue_radar/    workflow, agents, tools, store, signals, report, CLI
config/             agents.json (free-tier proxy) + Cortensor/OpenAI examples
demo/               the 1 min 32 s recording, committed for offline review
examples/           snapshot.json — 12 real issues + 8 merged PRs, captured 2026-12-02
probes/             deterministic SDK probes + mock provider
tests/              offline unit tests
docs/               BUILDING_BLOCKS_TESTED, WHAT_WE_LEARNED, SECURITY, DEMO_SCRIPT, PATCH_PROPOSAL,
                    OUTCOME_EVALUATION, BUILDER_QUICKSTART
tools/              rate-limit proxy for free tiers, and evaluate_recorded_run.py (reference vs run)
evidence/           raw probe output, provider-call logs, request dumps
STATUS.md           current state, next steps, known issues
RELEASE.md          version history
```

## Tests and probes

```bash
.venv/bin/pytest -q                       # 23 tests, no model needed (0.1.22, 0.1.24, 0.1.25)
PYTHONPATH=src:probes .venv/bin/python probes/run_probes.py   # 10 probes, ~10 s
```

The probe suite prints the `openminion` version it ran against and writes it next to
the results, so a verdict is never detached from the release it describes.

The demo video was re-rendered on 2026-12-13 from the same recorded run: the run footage is
untouched, and the probe panel and closing card now carry the 2026-12-13 probe run on
openminion 0.1.26 and the current test count (23).

## License

MIT. The snapshot in `examples/` is public GitHub data (issue text belongs to its
authors); it is included so the demo is reproducible without network access.
