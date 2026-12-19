# Issue Radar

**A repeatable issue-triage and release-notes agent for OpenMinion maintainers, built on the OpenMinion 0.1 Python SDK.**

**Application pin: `openminion` 0.1.22** (the range in `pyproject.toml` is `>=0.1.22,<0.2`);
additionally checked: 0.1.24, 0.1.25, 0.1.26 and 0.1.27 (0.1.27 last re-run 2026-12-19). The 38
offline tests pass on all five, on Python 3.12.16 (the CI workflow also declares a 3.11 leg, not run in this check), and the probe suite names the
release it ran on and records which findings were fixed upstream
(`evidence/probes/versions/`). `evidence/verification/manifest.json` holds the versions,
commands and hashes behind this README.

## Verify it in three steps (no API key, ~2 minutes)

```bash
git clone https://github.com/hhddyhiid/issue-radar && cd issue-radar
python3.12 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q                                   # 38 tests, no model, no network
PYTHONPATH=src:probes .venv/bin/python probes/run_probes.py   # 10 SDK probes, ~10 s
```

The third command prints a verdict per building block and writes
`evidence/probes/probes.{json,md}`.

Three commands, same code:

| Command | What it proves | Takes |
|---|---|---|
| `make demo-offline` | the whole pipeline — briefs, typed tool, store, staged proposals, report — against a scripted model and `examples/snapshot.json`; no network, no key | ~10 s |
| `make demo-gate` | the approval gate end to end: one scripted model turn through OpenMinion 0.1.27 ActionPolicy and the `approval_callback` gets **allow_once ×2 and deny ×1**, then renders `docs/index.html` from the same store | ~3 s |
| `make demo` | the same pipeline with a real model on the credential-free free tier | 4–6 min |

The 1 min 32 s recording below is the third one: free-tier model run recorded
2026-12-02, probe panel + closing card re-rendered 2026-12-19 on 0.1.27. It
predates v1.1 and does not show the approval gate or the dashboard — run
`make demo-gate` (~3 s) and open `docs/index.html` for those; the dashboard
screenshot is committed at `docs/img/dashboard.png`.

### What the probes returned (re-verified 2026-12-19)

| Probe | Building block | 0.1.22 | 0.1.24 | 0.1.25 | 0.1.26 | 0.1.27 |
|---|---|---|---|---|---|---|
| P01 | diagnostics | pass | pass | pass | pass | pass |
| P02 | `default_channel` in warn mode | **bug** | **bug** | pass (fixed, PR #864) | pass | pass |
| P03 | session bound to empty channel | **bug** | **bug** | pass (fixed) | pass | pass |
| P04 | two `@tool`s, one name | **bug** | **bug** | **bug** (#918) | **bug** | **bug** |
| P05 | `forced_tools` accepts unknown names | rough | rough | rough | rough | rough |
| P06 | nested Pydantic schemas | pass | pass | pass | pass | pass |
| P07 | `task_update` contract stated three ways | rough | rough | rough | rough | rough |
| P08 | `forced_tools` narrows the entry request | rough | rough | rough | rough | rough |
| P09 | `output_type` schema not sent | **bug** | **bug** | **bug** (#853) | **bug** | **bug** |
| P10 | invalid `task_update` discards the call | **bug** | **bug** | **bug** (#719) | **bug** | **bug** |

Five confirmed-bug verdicts on 0.1.22/0.1.24; **three still reproduce on 0.1.25**,
because P02 and P03 were fixed there — and on **0.1.26 and 0.1.27** (0.1.27 re-run 2026-12-19, results in
`evidence/probes/versions/0.1.27/`) the same three reproduce and the same 38 tests pass. Each probe says what it measures and which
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

**v1.1 dashboard screenshot and tour** — `docs/img/dashboard.png` (1440×1000) and a
13 s screen capture `docs/img/dashboard-tour.mp4` of `docs/index.html`: open the
recorded #922 decision, filter by approval status, the proposal table with its Run
column and the approval trail. Regenerate with `make demo-gate`.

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

## Human approval gate (local writes): triage stages, a human applies

Triage never writes anything a maintainer would consider "done". `submit_triage`
records the decision and stages what it implies as proposals with status `staged`
(SQLite table `proposals`):

| Proposal kind | What applying it does | Gated tool |
|---|---|---|
| `label` | adds the label to the run's local label plan | `apply_label` |
| `reply_draft` | writes the formal reply draft to `artifacts/replies/<proposal>.md` | `write_reply_draft` |
| `send_reply` | writes the ready-to-paste reply to `artifacts/outbox/<proposal>.md` | `send_reply` |

Each gated tool is declared `min_scope="WRITE_SAFE"` (`apply_label` also
`dangerous=True`), and the shipped `config/agents.json` gives every one of them
an `ask` rule. OpenMinion's ActionPolicy therefore answers `REQUIRE_CONFIRMATION`
and calls the turn's `approval_callback`:

- **deny** — OpenMinion answers *"Confirmation denied. The action was not run."*;
  the handler never runs and the proposal is recorded `denied` with an approval event;
- **allow_once** — OpenMinion creates an allow-once grant (`max_uses=1`) and runs
  the handler exactly once; the proposal becomes `applied`. The next write is a new
  question and asks again;
- **no callback / no operator** — nothing is applied; the turn reports
  `Policy confirmation required`.

The tests drive a real `Agent.run` against a mock provider for all three
outcomes (`tests/test_approval_gate.py`). Defence in depth in the handler itself:
it looks up the proposal's recorded approval event and refuses unless there is an
`allow_once` answer from the approval callback for that tool — a denied,
wrong-kind or unapproved staged proposal is refused even if the handler is called
directly. `issue-radar proposals` lists the proposals and the approval trail; the
run report and `artifacts/triage-*.json` carry the same rows.

```bash
make demo-gate     # offline: scripted model + real policy -> allow_once, allow_once, deny
```

Nothing here posts to GitHub: "apply" writes a local plan or file, and "send"
means writing the outbox entry a human then pastes.

## Interactive single-file dashboard

[`docs/index.html`](docs/index.html) is one self-contained HTML file (inline CSS +
JS, data embedded as JSON, **no CDN or network request**) rendered by
`scripts/demo_gate.py` / `issue-radar dashboard` from the same SQLite store:

- filter decisions by text, category, severity, approval status, `needs info`, P0/P1;
- open a decision for its evidence (rationale, suggested reply, confidence, duplicate)
  and the proposals it produced;
- read every proposal through staged / applied / denied with the
  approval-callback trail;
- compare the agent's decision with the hand-written reference decision set.

```bash
PYTHONPATH=src:probes .venv/bin/python scripts/demo_gate.py       # writes docs/index.html
PYTHONPATH=src .venv/bin/python -m issue_radar.cli --db var/gate-demo.db dashboard --out docs/index.html
```

`docs/index.html` holds the three decisions of the recorded free-tier run
(#922 model, #905/#913 fallbacks) plus the offline gate demo above — the page's
source line says exactly that. It does not invent decisions for the other nine
snapshot issues; those stay in the triage table only when a run makes them.

## What one run produces

- `artifacts/triage-<run>.md` — severity table, “needs attention” section with a
  suggested reply per P0/P1, duplicate candidates, and run statistics.
- `artifacts/triage-<run>.json` — the same decisions as machine-readable data,
  including the tool-call log.
- `artifacts/release-notes-<version>.md` — grouped notes drafted from merged PRs
  (same tool-validated pattern, `submit_release_notes`).
- Rows in `var/issue-radar.db` — durable memory that makes the next run incremental.

A real excerpt from the 2026-12-02 recorded run (`examples/recorded/triage-6c9a56e6b552.json`,
issue numbers are real, text trimmed):

| # | Issue | Category | Sev | Area | Dup | Conf | Needs info |
|---|-------|----------|-----|------|-----|------|------------|
| #922 | config: a profile whose `name` differs from its key fails the first Agent.run | bug | P2 | config | — | 0.92 | no |

A later recorded run of the same issue (2026-12-11, `evidence/outcome/run-0423818bc1c7.md`)
classified #922 as **P1**, confidence 0.88 — both are model decisions and both are
shown with their rationale in `docs/OUTCOME_EVALUATION.md` and the dashboard. The
offline `make demo-offline` script also replays a scripted #922 P2/0.92 decision; it
is labelled as a scripted mock, not a model run.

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
| Action policy / approvals | `config/agents.json` + `proposals.py` | `submit_triage` and `submit_release_notes` auto; `propose_label` stages only; the three `WRITE_SAFE` gated writes (`apply_label`, `write_reply_draft`, `send_reply`) are `ask` and go through `approval_callback` (allow once / deny) |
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

Issue Radar does **not** write to GitHub. Triage stages proposals; the only tools
that apply one (`apply_label`, `write_reply_draft`, `send_reply`) are
`WRITE_SAFE`/`dangerous`, carry an `ask` rule in `config/agents.json`, and run only
after an `allow_once` answer from the `approval_callback`. With no operator the
answer is deny. "Applying" writes a local label-plan row or a file under
`artifacts/replies/` / `artifacts/outbox/`, never a network call. The default run
is read-only against public data.
Issue text is untrusted input that the model reads, so the boundary is about actions:
no tool in this project posts, labels, closes or writes back to GitHub, so a successful
prompt injection cannot make the agent act on GitHub. It can still influence what is
written locally — a stored decision, a staged proposal, a suggested reply, a report
file — and those local writes are the SQLite store, the `artifacts/` report pair and,
only with `--apply` and approval, an applied proposal. The full boundary —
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
| One-file interactive report | [`docs/index.html`](docs/index.html) — filters, evidence, approval trail |

## Repository layout

```
src/issue_radar/    workflow, agents, tools, proposals (staging + approval gate), store, signals,
                    report, dashboard (single-file HTML), CLI
config/             agents.json (free-tier proxy + action rules) + Cortensor/OpenAI examples
demo/               the 1 min 32 s recording, committed for offline review
docs/               index.html (interactive report), BUILDING_BLOCKS_TESTED, WHAT_WE_LEARNED,
                    SECURITY, DEMO_SCRIPT, PATCH_PROPOSAL, OUTCOME_EVALUATION, BUILDER_QUICKSTART
examples/           snapshot.json — 12 real issues + 8 merged PRs, captured 2026-12-02;
                    reference-decisions.json (hand-written reference set)
probes/             deterministic SDK probes + mock provider
scripts/            demo.sh, demo_offline.py, demo_gate.py, eval_all.sh
tests/              offline unit tests (38)
tools/              rate-limit proxy for free tiers, render_demo.py, evaluate_recorded_run.py
evidence/           raw probe output, provider-call logs, request dumps
STATUS.md           current state, next steps, known issues
RELEASE.md          version history
```

## Tests and probes

```bash
.venv/bin/pytest -q                       # 38 tests, no model needed (0.1.22 → 0.1.27)
PYTHONPATH=src:probes .venv/bin/python probes/run_probes.py   # 10 probes, ~10 s
```

The probe suite prints the `openminion` version it ran against and writes it next to
the results, so a verdict is never detached from the release it describes.
`evidence/verification/tests-matrix-2026-12-19.txt` holds the `38 passed` output for
each of 0.1.22, 0.1.24, 0.1.25, 0.1.26 and 0.1.27, the per-release evidence behind
the "all five" claim above.

The demo video was re-rendered on 2026-12-19 from the same recorded run: the run footage is
untouched, and the probe panel and closing card now carry the 2026-12-19 probe run on
openminion 0.1.27 and the current test count (38).

## License

MIT. The snapshot in `examples/` is public GitHub data (issue text belongs to its
authors); it is included so the demo is reproducible without network access.
