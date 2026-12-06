# Triage Minion

A repeatable GitHub issue-triage agent built on the **OpenMinion 0.1 Python SDK**
(`openminion==0.1.25`). It turns the newest untriaged issues of a repository into
a maintainer-ready brief — severity-ordered table, one next action per issue, a
suggested label set — and keeps a ledger so the next run covers only what is new.

Cortensor Hackathon #5 submission.

- **Standalone public repository (source of truth):** https://github.com/RoQuKftas/minion-triage
- **Demo video (1:48, 1280×720, unlisted):** https://youtu.be/g3sz0a3ANik
  (also in the repository: https://github.com/RoQuKftas/minion-triage/raw/main/video/minion-triage-demo.mp4)
- **Building Blocks Tested:** [`BUILDING_BLOCKS_TESTED.md`](./BUILDING_BLOCKS_TESTED.md)
- **What We Learned (product feedback):** [`WHAT_WE_LEARNED.md`](./WHAT_WE_LEARNED.md)

## Why this workflow

The hackathon asks for one useful, repeatable workflow. Issue triage is repeatable
by construction (new issues arrive every day), it needs a real model
(classification and next-action writing are judgement calls), and it is the kind
of maintenance work a small team running a node or an SDK-based agent does not get
to. The output is a file a maintainer can act on today, and every run is
reproducible from the ledger.

## OpenMinion SDK workflow

```
GitHub REST (issues)  ──►  Agent.run(...) with output_type=TriageReport  ──►  reports/*.md + *.json
                                   │                                              │
                                   ├── @tool fetch_new_issues (READ_ONLY)         └── state/seen.json ledger
                                   └── @tool propose_label_change (WRITE, approval-gated)
```

| Mode | What the runtime does | Provider calls per run | Use it when |
| --- | --- | --- | --- |
| `--mode inline` (default in the demo) | The application fetches issues, the model classifies them, the app renders the report | 3–4 | any provider, including a rate-limited free gateway |
| `--mode tools` | The model calls `fetch_new_issues` and, for critical/high bugs, an approval-gated `propose_label_change` | 8 | a metered key, Portal, or a local model (see F-01) |

Both modes use the same session ids, ledger, renderer, and tests. SDK surfaces
exercised: `Agent` context manager and `run()`, `output_type` typed output,
`@tool(min_scope=…, idempotent=…)` policy metadata, `approval_callback`, session
ids reused across processes, and provider-neutral configuration.

## Setup

```bash
python3.11 -m venv .venv && source .venv/bin/activate
pip install -e .            # installs openminion 0.1.x and pydantic
openminion setup --no-chat  # choose a provider: OpenAI, Groq, Ollama, cortensor-portal ...
export OPENAI_COMPATIBLE_API_KEY=...   # or the variable your provider preset uses
openminion doctor --check-turn         # one bounded provider call
```

## Run

```bash
# 4 real issues, model-backed, writes reports/ and state/seen.json
minion-triage triage --repo openminion/openminion --limit 4 --mode inline

# tool-using mode with a human approval gate on label changes
minion-triage triage --repo openminion/openminion --limit 5 --mode tools --approve-labels ask

# draft a maintainer reply in the same session as the triage run (session continuity)
minion-triage followup --repo openminion/openminion --issue 1012

# no model at all: render a recorded report (used by CI)
minion-triage triage --replay tests/fixtures/report.json
```

Key flags: `--config` (an `agents.json`), `--session`, `--approve-labels ask|allow|deny`,
`--apply` (really POST labels; needs `GITHUB_TOKEN`, otherwise the label change is a dry run).

### Run without an API key

`scripts/run_live.py` starts a local pacing proxy, then runs one turn against a
free OpenAI-compatible gateway that allows one reply per 45 seconds. It exists
only so the demo can be reproduced without a key; with any real key you can drop
it (see `WHAT_WE_LEARNED.md`, F-04).

```bash
openminion setup --provider custom-openai-compatible \
  --base-url https://text.pollinations.ai/openai --model openai-fast --no-chat
OPENMINION_BASE_CONFIG=$HOME/.openminion/agents.json \
  python scripts/run_live.py -- triage --mode inline --limit 4
```

## What a run produces

`reports/triage-2026-12-06-2213.md` — the recorded 22:13 KST run against
`openminion/openminion` (#1012, #1011, #1010, #1009), with severity, area,
missing-reproduction flag, suggested labels and a next action per issue; the same
data as JSON next to it; and `state/seen.json`, the ledger that makes the second
run incremental. `runs/triage-run-requests.jsonl` holds the three gateway
requests of that run (sizes 11,325 → 12,921 → 4,835 characters, all HTTP 200).

## Tests

```bash
python -m pytest -q          # 9 tests, ~1 s, no network
```

Nine offline tests (no network, no model, no OpenMinion runtime import for the
pure parts). `tests/scripted_model.py` is a scripted OpenAI-compatible model that
answers the runtime's housekeeping calls itself and records every request, so a
whole turn can be inspected without a provider:

```bash
OPENMINION_BASE_CONFIG=$HOME/.openminion/agents.json python tests/run_scripted.py
```

## Layout of this directory

```
minion_triage/     cli, GitHub client, pydantic schema, ledger, renderer, SDK tools, pacing proxy
tests/             9 offline tests, scripted model, captured fixtures
scripts/           live run with pacing proxy, session probe, demo renderer
reports/           generated triage briefs (Markdown + JSON)
runs/              gateway request logs and probe output used as evidence in the reports
state/seen.json    the triage ledger after the demo run
BUILDING_BLOCKS_TESTED.md   what worked and what broke, per OpenMinion building block
WHAT_WE_LEARNED.md          the same findings as actionable product feedback
DEMO_SCRIPT.md              shot list for the 1–5 minute demo video
```

## Use of AI and third-party code

AI-assisted development is allowed by the hackathon rules, so this is stated
plainly: the code, tests, and documents were written with an AI coding assistant,
working from live runs against OpenMinion `0.1.25`. Every claim in
`BUILDING_BLOCKS_TESTED.md` carries the command or log that produced it under
`runs/`, and the author can explain and re-run each one.

Dependencies: `openminion` (Apache-2.0) and `pydantic` (MIT). GitHub data comes
from the public REST API; no third-party data is vendored except the captured
issue payloads in `tests/fixtures/`, which are public issues of
`openminion/openminion`.

## License

MIT (`LICENSE` in this directory), matching the shared MIT License this hub asks
every project to use. The standalone repository carries the same file.
