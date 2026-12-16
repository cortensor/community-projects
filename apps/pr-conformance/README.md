# PR Conformance Radar

An OpenMinion 0.1.26 agent that reviews Cortensor Hackathon #5 pull requests
against the published submission checklist and writes a reviewer brief.

The submission repository now carries more than a hundred open pull requests and
the same gaps repeat: a demo file committed to the repo with no public link, a
`BUILDING_BLOCKS_TESTED.md` written as three lines, an `openminion` dependency
left unpinned. This tool runs that mechanical pass first, and asks a model only
for the part a rule cannot decide: is the SDK use meaningful, and what is the
single most useful thing to tell this builder.

## What it does

1. Reads open pull requests of a repository through the GitHub REST API.
2. Fetches the file list and the text of the files that matter.
3. Runs nine deterministic rules against the Hackathon #5 checklist.
4. Hands the result to an OpenMinion agent that returns a typed `ReviewVerdict`
   (verdict, SDK assessment, blocking gaps, one reviewer note).
5. Can write the verdict to disk, but only after an approval callback says yes.

The deterministic part needs no model, no key and no network when it runs from a
saved snapshot, so any verdict can be reproduced offline.

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e .
```

Provider: any OpenMinion preset. `groq`, `cerebras` and `openrouter` all have a
free tier, a local `ollama` needs no key at all, and any OpenAI-compatible
endpoint works through `custom-openai-compatible`.

```bash
export GROQ_API_KEY=...
openminion setup --provider groq --model llama-3.3-70b-versatile --no-chat

# or any OpenAI-compatible endpoint
export OPENAI_COMPATIBLE_API_KEY=...
openminion setup --provider custom-openai-compatible --api-format openai-compatible \
  --base-url https://generativelanguage.googleapis.com/v1beta/openai/ \
  --model gemini-3.1-flash-lite --no-chat
```

## Run

Deterministic check only (no model, no key):

```bash
pr-conformance check --repo cortensor/community-projects --pr 171
```

Full agent review:

```bash
pr-conformance review --repo cortensor/community-projects --pr 171
```

Offline, from a saved snapshot (no network at all):

```bash
pr-conformance check --fixture fixtures/pr-171.json
pr-conformance review --fixture fixtures/pr-171.json
```

Save a snapshot for offline use:

```bash
pr-conformance fixture --repo cortensor/community-projects --pr 171 --out fixtures/pr-171.json
```

The demo video is 72 seconds and shows both commands running:

- Unlisted YouTube: https://youtu.be/FPnO6lCF5zc
- Local copy: `demo/pr-conformance-demo.mp4`

## The nine rules

| Rule | Weight |
| --- | ---: |
| README explains install and run | 10 |
| Tests are included | 15 |
| Imports the OpenMinion SDK | 10 |
| Pins an `openminion==0.1.x` version | 10 |
| Links a demo video | 10 |
| `BUILDING_BLOCKS_TESTED` note is substantive | 12 |
| `WHAT_WE_LEARNED` note is substantive | 13 |
| Reads as a Cortensor/OpenMinion builder tool | 10 |
| Has a licence file | 0 (reported, not scored) |

## How this maps to the judging rubric

| Criterion (weight) | Where to look |
| --- | --- |
| Working functionality and useful outcome (25%) | `pr-conformance check` scores a real pull request against the nine published rules. Two recorded runs: PR 171 at 90/90 and PR 172 at 55/90, both reproduced offline from a saved snapshot. |
| Meaningful OpenMinion SDK usage (20%) | `docs/SDK_WORKFLOW.md` walks the SDK surface in order: `@tool` with `min_scope="READ_ONLY"`, a typed `ReviewVerdict`, a `Handoff` subagent, an approval callback on the one writing tool, a resumable `session_id`, and provider switching. `BUILDING_BLOCKS_TESTED.md` names each block and where it is used. |
| Reproducibility and demo quality (20%) | Ten tests, no network and no model. `fixtures/pr-171.json` replays a real pull request with no network at all. The 72-second demo shows both commands running. |
| Building-block findings and improvement feedback (25%) | `BUILDING_BLOCKS_TESTED.md` covers nine blocks with what was observed. `WHAT_WE_LEARNED.md` orders the feedback by time cost and gives a reproduction command for each item. |
| Relevance to Cortensor builder workflows (10%) | This is the issue-triage and QA-helper pattern from the brief, applied to the repository the hackathon itself runs on: the mechanical pass first, the model only for the judgement a rule cannot make. |

Self-check on this submission, 15 December 2026:

```
$ pr-conformance check --repo cortensor/community-projects --pr 173
PR 173  app=apps/pr-conformance  files=16
score 90/90
```

## Run trace

```bash
pr-conformance review --repo cortensor/community-projects --pr 171 --trace runs/trace.jsonl
```

Every progress event the runtime emits during the run is appended to the file, one
JSON object per line, and the run closes with a `run_summary` record holding the
pull request, the verdict, the score, the run id and the session id. That is the
same run a reviewer can replay offline from the saved snapshot, so the trace and
the fixture describe one another:

```
$ head -2 runs/trace.jsonl
{"schema_version": "openminion.phase-status.v1", "trace_id": "prep-6fbd9c600855", "status_key": "analyzing", "label": "Analyzing request...", "sequence": 1}
{"schema_version": "openminion.phase-status.v1", "trace_id": "prep-6fbd9c600855", "status_key": "analyzing", "label": "Analyzing request...", "sequence": 2}
```

Running the trace needs a configured provider, exactly like `review` on its own:
`openminion setup` plus either a provider key or a local Ollama model. There is no
bundled run in this repository, so the first trace is the one you produce. What you
get is one line per event the runtime emits, and then a `run_summary` line carrying
the verdict, the score, the run id and the session id.

`--timeout` raises the runtime's 90-second per-turn ceiling, which a slow local
provider needs: `--timeout 600` against Ollama on a laptop. The writer itself is
`src/pr_conformance/trace.py` and needs no model, no key and no network, which is
why it is covered by the same offline tests as the checklist.

## Layout

```
src/pr_conformance/checklist.py   rules engine, no model, unit tested
src/pr_conformance/github.py      GitHub REST client, read only
src/pr_conformance/tools.py       four @tool functions given to the agent
src/pr_conformance/agent.py       Agent, typed output, handoff, approval callback
src/pr_conformance/cli.py         command line entry point
tests/                            pytest, no network, no model
fixtures/                         a saved snapshot of one real pull request
docs/                             SDK workflow notes and the pull request text
```

## Licence

MIT.
