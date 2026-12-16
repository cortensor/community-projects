# Gauntlet

Gauntlet checks which OpenMinion building blocks work on a given model, and turns every failure into a classified, deduplicated bug report.

It runs 36 probes across the 10 building blocks named in the Cortensor Hackathon #5 brief (execution, models, tools, permissions, sessions, memory, skills, tasks, delegation, diagnostics) against Cortensor Portal, Groq (gpt-oss-20b, gpt-oss-120b, Qwen), Gemini 3.5 Flash-Lite, Gemma 4 31B or an offline echo model. When a probe fails, a triage agent built with the OpenMinion SDK reads the failure, searches the 350+ existing OpenMinion issues, reads SDK source, produces a typed verdict, has a reviewer subagent check it, and asks a human before saving a draft report.

Built for [Cortensor Hackathon #5](https://dorahacks.io/hackathon/2418/detail) on OpenMinion `0.1.26`.

**Live snapshot:** https://openminion-gauntlet.vercel.app (landing page at `/`, dashboard at `/app`, built from the stored runs in this repo)

- [Building Blocks Tested](BUILDING_BLOCKS_TESTED.md): generated from real runs
- [What We Learned](WHAT_WE_LEARNED.md): product feedback for OpenMinion and Cortensor
- [Upstream](UPSTREAM.md): the original bug we found, its issue and fix PR

## Submission checklist (Cortensor Hackathon #5)

| Requirement | Where |
|---|---|
| Public source and README with setup and run steps | this repo, [Quick start](#quick-start) |
| Short explanation of the OpenMinion SDK workflow | [The workflow](#the-workflow), [OpenMinion SDK usage](#openminion-sdk-usage) |
| One working example | `gauntlet run --target echo` (no key), live runs on the [snapshot](https://openminion-gauntlet.vercel.app/app) |
| 1 to 5 minute demo video | [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) (video link added at submission) |
| Building Blocks Tested note | [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md) |
| What We Learned note | [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md) |
| Tests | 43 offline tests plus the echo suite, run in [CI](.github/workflows/tests.yml) on Python 3.11 and 3.12 |
| Gemma 4 testing | `gauntlet run --target gemma` (`gemma-4-31b-it`) |
| Original bugs, issues and fix PRs | two found; [UPSTREAM.md](UPSTREAM.md) |

## Quick start

Python 3.11+.

```bash
git clone https://github.com/codeswithroh/openminion-gauntlet && cd openminion-gauntlet
python3.11 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env          # add CORTENSOR_API_KEY, GROQ_API_KEY and/or GEMINI_API_KEY
```

Run the offline suite (no key, about 10 seconds):

```bash
gauntlet run --target echo
```

Run against real models, then triage and report:

```bash
gauntlet run --target cortensor-portal --target groq
gauntlet triage --run <run id printed above>
gauntlet report                # writes BUILDING_BLOCKS_TESTED.md
gauntlet serve                 # dashboard at http://127.0.0.1:8787
```

Other commands:

```bash
gauntlet targets               # which targets have keys
gauntlet probes                # every probe, grouped by block
gauntlet run --target groq --probes permissions,tools.forced_call   # a block or single probes
gauntlet issues sync           # refresh the local OpenMinion issue index
gauntlet issues search "forced_tools typo"
gauntlet publish               # static snapshot of the dashboard into site/
pytest -q                      # offline tests, includes the echo suite
```

`gauntlet run` exits 1 when any probe fails or errors, so it can gate an SDK upgrade in CI.

## The workflow

```
gauntlet run ─► worker process per target (own OPENMINION_HOME)
                 └─ 36 probes, each an OpenMinion Agent / APIRuntime call with a checkable side effect
                 └─ results, latency, tokens, request ids ─► SQLite

gauntlet triage ─► investigator Agent  (tools: get_probe_failure, search_known_issues, read_sdk_source;
                                        instructions: skills/gauntlet-triage/SKILL.md)
                ─► classifier Agent    (typed submit_verdict tool, validated as TriageVerdict)
                ─► reviewer subagent() (checks the verdict against the evidence)
                ─► publisher Agent     (save_bug_draft: a write tool, so OpenMinion asks a human first)

gauntlet report ─► BUILDING_BLOCKS_TESTED.md from the stored runs
```

### How a probe decides pass or fail

Probes never judge how an answer sounds. Each one checks something the model cannot guess:

- a random canary token that only a tool or an earlier turn knows (`tools.forced_call`, `sessions.continuity`)
- a counter inside a Python tool (`permissions.write_denied` passes only if the denied tool body never ran)
- the Python type a tool argument arrived as (`tools.typed_args`)
- wall-clock timing (`execution.turn_deadline`, `execution.cancel`)
- the documented contract (`tasks.stream_contract` checks schema version and sequence order)

Probes that need no model (`needs_model=False`) also run on the echo target, so 11 of them work with no key at all.

Each target gets its own OpenMinion home under `.gauntlet/targets/<id>/`, created with `openminion config init` and `openminion setup --provider <preset> --no-chat`. Keys are read from the environment at run time and are never written into configs, reports or the database.

## OpenMinion SDK usage

| SDK surface | Where Gauntlet uses it |
|---|---|
| `Agent(instructions, tools, forced_tools, session_id, output_type, handoffs)` | every probe; the four triage agents |
| `@tool(min_scope=..., idempotent=..., dangerous=...)` and bare `@tool` | probe tools; triage tools; `save_bug_draft` |
| `approval_callback` | permission probes; the dashboard's Allow once / Deny buttons |
| `run(..., thread_id=...)` | `sessions.thread_resume_confirmation` |
| `run(..., cancel_event=..., timeout_seconds=...)`, `TurnTimeoutError` | execution probes |
| `output_type=` Pydantic, `AgentOutputValidationError` | `models.structured_output` (the triage classifier uses a typed tool instead; see What We Learned §3) |
| `subagent()`, `Handoff` | delegation probes; triage reviewer |
| `APIRuntime.submit_turn()`, `RuntimeTurnHandle.stream()`, `idempotency_key` | task probes |
| `MemoryBundle` | memory probes |
| `ProviderError` with `code` / `details` | error accounting, `diagnostics.provider_error_typed` |
| `AgentRunResult.metadata` / `.stats` | tokens, LLM calls, tool errors, request ids per probe |
| `openminion skill test`, `skill ingest`, `skill list` | skill probes on Gauntlet's own `SKILL.md` |
| `openminion doctor --json`, `status readiness --json` | diagnostics probes |
| `openminion config init`, `openminion setup --no-chat` | per-target isolated setup |

## Dashboard

`gauntlet serve` starts a local dashboard. `/` is a short landing page; `/app` is the dashboard:

- **Overview**: the focus target's result, 4 stat cards with sparklines, pass rate over time per target, status donut, a block × target heatmap (click a cell for its probes), probe time per target, the probes not passing, the triage agent's latest findings, a run calendar and recent runs
- **Runs**: a stacked result bar per run, search, filters by status, target and day; click for every probe, live while it runs
- **Probes**: block tabs and a probe × target grid of status dots; filter to probes failing somewhere
- **Compare**: two targets side by side with a pass-rate-by-block radar and the probes where they split (Cortensor Portal and Groq serve the same gpt-oss-20b)
- **Findings**: the triage pipeline with counts, then a board of new bugs, known issues and provider limits, each with its draft
- **Models**: one card per target with its pass rate, block tiles, trend and Run / Compare buttons
- **Known issues**: the 352 indexed OpenMinion issues, searchable by text, state and label, with the probes that cover each one
- **Report**: the Building Blocks Tested markdown, copy or download

Press ⌘K (or `/`) to search probes, runs, findings and issues from anywhere; keys 1 to 8 switch pages.

Open a failed probe and press **Triage with agent** to watch the investigator, classifier and reviewer run, then approve or deny saving the draft.

### Running on an 8k tokens-per-minute free tier

A plain `Agent()` with no tools sends OpenMinion's full entry router on its first request: 8 control tools and a 17 KB system prompt, 44,797 bytes in all (probe `execution.prompt_budget`). That alone is over Groq's free-tier limit of 8,000 tokens per minute, so every turn fails with HTTP 413 after nine retried requests ([#1074](https://github.com/openminion/openminion/issues/1074)). Attaching one SDK tool switches OpenMinion to a lean path of about 11 KB. Gauntlet gives tool-less probe agents one read-only `utc_date` tool for that reason, on every target alike, and paces probes by the tokens each one used.

## Hosting the snapshot

`gauntlet publish` writes `site/`: the landing page, the dashboard, and every stored run as JSON, with keys, provider org IDs and home paths removed. `vercel.json` serves `site/` and maps the dashboard's `/api/*` GET paths onto those files, so the same `app.js` runs in both places. On the static build, **Run suite** and **Triage with agent** show the local commands instead, since both need a provider key.

## Project layout

```
gauntlet/
  targets.py        target list, isolated OpenMinion homes, .env loading
  probes/           36 probes: core.py (execution, models, tools),
                    control.py (permissions, sessions, delegation),
                    platform.py (memory, skills, tasks, diagnostics)
  worker.py         runs one target's probes in its own process
  runner.py         starts workers, stores results, streams events
  triage.py         the four-agent triage pipeline
  known_issues.py   local BM25 index of OpenMinion GitHub issues
  report.py         dashboard summary and BUILDING_BLOCKS_TESTED.md
  publish.py        static snapshot for Vercel
  redact.py         strips keys, org IDs and home paths before anything is stored
  server.py         FastAPI app: pages, JSON API, SSE
  web/              landing page and dashboard (plain HTML/CSS/JS)
skills/gauntlet-triage/SKILL.md   the triage procedure (passes `openminion skill test`)
data/known_issues.json            issue index snapshot
tests/                            offline tests
```

## Dependencies

`openminion==0.1.26` (Apache-2.0), `pydantic`, `fastapi`, `uvicorn`. The dashboard and landing page have no build step. They load fonts from Google Fonts, and the landing page loads GSAP and Lenis from jsDelivr for scroll animation; both pages still work if those fail to load. Issue data comes from the public GitHub API for `openminion/openminion`.

## License

Apache-2.0
