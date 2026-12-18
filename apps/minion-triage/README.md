# MinionTriage

**A GitHub issue triage agent built on the OpenMinion 0.1 Python SDK** —
built for [Cortensor Hackathon #5](https://dorahacks.io/hackathon/2418/detail).

MinionTriage takes the newest open issues of a GitHub repository and produces
a maintainer-ready triage report: every issue classified by category
(bug / feature / docs / question / other) and priority (P0–P3), with a
one-line summary, suggested labels, a "needs info" flag for under-specified
reports, and the reasoning behind each call.

## Why

Issue triage is the highest-frequency chore in open-source maintenance, and
it is exactly the shape OpenMinion is good at: one read-only data tool, one
structured reasoning step, one approval-gated write. MinionTriage is a small,
honest slice of that workflow — no frontend, no multi-agent theatre, just a
repeatable run a maintainer can schedule.

## How it works (OpenMinion SDK workflow)

One triage run is **three `Agent` runs sharing one session id**:

1. **Fetch** — an `Agent` with a `@tool(min_scope="READ_ONLY")` function
   (`fetch_open_issues`) pulls open issues from the GitHub REST API.
   `forced_tools` makes the first model decision the tool call.
2. **Classify** — an `Agent` with `output_type=IssueTriage` (a Pydantic
   schema) classifies each issue into validated, typed triage data.
   Invalid model output raises `AgentOutputValidationError`; the workflow
   retries with the validation error fed back, and an issue that still
   fails is reported as an explicit "needs manual triage" fallback entry
   instead of being dropped.
3. **Save** — the report is rendered to Markdown by deterministic code, then
   an `Agent` with a default-scope write tool (`save_triage_report`) saves
   it. Because the tool is a local write, OpenMinion's action policy routes
   it through the run's `approval_callback` first — nothing touches disk
   without an explicit approval decision, and every decision is logged.

Building blocks exercised: agent execution, tools, tool permissions/scopes,
forced tool calls, structured output, sessions, approval callbacks, provider
configuration (OpenAI-compatible adapter), error handling (`ProviderError`).
Details and findings: [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md)
and [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md).

## Setup

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e .
pytest            # 7 offline tests, no provider needed
```

Provider configuration lives in an OpenMinion `agents.json`. Three
profiles ship with the repo:

- `agents.gemini.json` — **the verified end-to-end route.** Gemini 2.5
  Flash through the bundled OpenAI-compatible shim
  (`tools/gemini_shim.py`), which forwards to a Gemini API helper
  (`GEMINI_HELPER` env var points at any executable that takes
  `generate "<prompt>" <model>`; the key stays with the helper, never in
  this repo). Needed because the SDK's llmctl provider-plugin path
  cannot currently be selected from an agent profile — see
  WHAT_WE_LEARNED.md §7.

```bash
python3 tools/gemini_shim.py --port 8800 &
minion-triage run --repo openminion/openminion --limit 5 \
    --config agents.gemini.json --out triage-report.md --yes
```

- `agents.json` — direct Pollinations anonymous endpoint
  (`https://text.pollinations.ai/openai`, model `openai`, no key, $0).
  Works, but the anonymous tier allows **1 reply / 45 s per IP**, which a
  multi-call agent turn will hit.
- `agents.paced.json` — same provider through the bundled pacing proxy:

```bash
python3 tools/pollinations_pacer.py --port 8799 --min-interval 46 &
minion-triage run --repo openminion/openminion --limit 5 \
    --config agents.paced.json --out triage-report.md --yes
```

Any other OpenAI-compatible provider (Cortensor Portal, GitHub Models,
OpenAI, a local Ollama via its OpenAI endpoint, …) works by editing
`base_url` / `model` / `api_key_env` in the profile — the application code
does not change.

## Usage

```bash
# Live run against any public repo
minion-triage run --repo owner/name --limit 5 --config agents.paced.json --yes

# Ask before saving instead of auto-approving
minion-triage run --repo owner/name --config agents.paced.json --interactive

# Offline mode: classify a saved issues JSON (examples/sample_issues.json)
minion-triage run --issues-file examples/sample_issues.json \
    --config agents.paced.json --yes
```

Set `GITHUB_TOKEN` in the environment to raise the GitHub API rate limit;
public repos also work unauthenticated.

## Live run evidence

This agent has been run end-to-end against a real repository
(`openminion/openminion`) with a real model (Gemini 2.5 Flash) — most
recently on **2026-12-15**, when it fetched and triaged that day's newest
open issues. Run outputs, the console log, and test results are collected
in [`EVIDENCE.md`](EVIDENCE.md).

## Demo

[`demo/demo.mp4`](demo/demo.mp4) (1 min 35 s) shows a real live run
against `openminion/openminion` via the Gemini profile: the offline test
suite, then fetch → classify (including the retry ladder absorbing two
validation failures with explicit fallback entries) → highlights →
approval-gated save, then the generated report. Only the silent waiting
gaps are compressed; nothing is edited or reordered. A sample output is
also checked in as [`triage-report.md`](triage-report.md).

## Layout

```
src/minion_triage/
  models.py    TriageReport / IssueTriage Pydantic schema
  tools.py     fetch_open_issues (READ_ONLY) / save_triage_report (write)
  render.py    deterministic Markdown rendering (model classifies, code formats)
  agent.py     the three-step workflow, one session id
  cli.py       minion-triage run ...
tools/
  gemini_shim.py          OpenAI-compatible shim in front of a Gemini helper
  pollinations_pacer.py   rate-limit pacing proxy for free-tier providers
examples/sample_issues.json   offline fixture
tests/                      offline pytest suite
```

## License

MIT — see [LICENSE](LICENSE).
