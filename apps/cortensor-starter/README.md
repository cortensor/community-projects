# Cortensor Starter

Your first OpenMinion agent on Cortensor, with each first-run trap checked before it costs
you an hour.

[![CI](https://github.com/Sanchay117/cortensor-starter/actions/workflows/ci.yml/badge.svg)](https://github.com/Sanchay117/cortensor-starter/actions/workflows/ci.yml)
[Demo video, 3:20](https://youtu.be/GUb-dtMfWWo) · [Try it in 60 seconds](#for-judges-try-it-in-60-seconds) ·
[Findings for OpenMinion and Cortensor](upstream/FINDINGS.md) ·
[Building Blocks Tested](BUILDING_BLOCKS_TESTED.md) · [What We Learned](WHAT_WE_LEARNED.md)

A community project for Cortensor Hackathon #5, not an official Cortensor or OpenMinion repository.

**The problem.** Someone trying OpenMinion on Cortensor for the first time hits traps before
their first agent answers. We hit these, and each one was silent or misleading:
- Our first CLI run (Dec 14) failed with a session-ownership error that hid the real cause, a
  model that was never pulled ([#603](https://github.com/openminion/openminion/issues/603)).
- Adding a Portal agent without a key stopped every agent from starting, the local one too,
  with an error that names "OpenAI" ([finding 2](upstream/FINDINGS.md#2-filed-as-1254)).
- Ollama's default 4,096-token window cut the start of OpenMinion's longer prompts (4,366 to
  4,468 tokens, measured Dec 14), so the agent lost the user's request
  ([#725](https://github.com/openminion/openminion/issues/725)).
- Cortensor Portal finished 373 of 882 requests in the 24 hours to Dec 17 2026, 11:40 UTC
  (42%, Portal's public status API), while one OpenMinion turn that uses a tool made 7 to 15
  model calls in our runs and OpenMinion does not retry a failed one ([#888](https://github.com/openminion/openminion/issues/888)).

**What it is.** A clone-and-run starter: a preflight that names each trap with its fix, an
example agent worth copying, four model profiles, a receipt for every agent turn, and offline
tests with CI.

**How it works.**
1. `starter doctor` checks each first-run trap and prints the fix, with the upstream issue
   where there is one.
2. `starter explain "<your error>"` is an OpenMinion agent that tells you whether your error is
   a known bug. It reads the closest issue on OpenMinion's tracker, and the starter's code
   checks the answer against what it read. If nothing matches, it drafts a bug report and
   saves it only if you approve. Nothing is ever posted.
3. Every agent turn leaves a receipt: model calls by purpose, tokens, time, run and request
   ids. Profiles wire the same agent to a local model, to Cortensor Portal or to your own
   Cortensor router (doctor checks the router settings, but we have no node, so that route has
   not run).

**A real run, shown uncut in the video.** Dec 16 2026 at 00:14 IST (Dec 15, 18:45 UTC on the
receipt), `llama3.1:8b` on a laptop through Ollama. The agent named the right issue, but it also
suggested a flag that the issue's own results table shows failing, so the starter flagged that
flag and showed the command that works. The whole transcript, the receipt and each model call
are in [runs/2026-12-16-take3](runs/2026-12-16-take3/):

```
$ uv run starter explain "ValueError: Session 'cli-run' belongs to target 'api-user', not 'cli-user'"
...
Known issue: #603 (the agent's confidence: high)
  https://github.com/openminion/openminion/issues/603
Evidence: the issue quotes your error word for word.
What is going wrong: In-process runs fail with a session-ownership ValueError after any
daemon-routed turn due to a mismatch between the target and session ownership.
Workaround the agent suggested: Use `--reset-session` or create a new session id with
`--session <new-id>` before running the in-process command.
Careful: #603 reports `--reset-session` failing:
  | `run --session cli-run --reset-session` | rc=1, same `ValueError` (reset does not bypass
  the ownership check) |
and shows this working instead:
  | `run --session <new-id>` | rc=0, creates `<new-id>` as `cli-user` |
Next step: Check the issue #603 for further information and consider contributing to the
fix.

Receipts, one per agent turn (`starter receipts` shows them all):
  2026-12-15T18:45:16+00:00  explain/check  local/llama3.1:8b-ctx8k  ok  72.3 s
    7 model call(s) (act 3, entry 1, freshness_classify 1, judge 1, reflect 1), 1 tool
  call(s), 20,189 tokens in, 626 out
    run 5cc3575ad22c4a568e13f73c52122a9f  request 82dba81cd4814fdca16480ea1ecfee5c
```

An error nobody has filed (Dec 14, abridged). The agent's guess (#717, with high confidence)
fails the evidence check, so it becomes a lead and the agent drafts a report, saved only after
you approve:

```
$ uv run starter explain "RuntimeError: OpenAI provider selected but API key is missing (running agent 'local')"
...
  [ 71.7 s] no confirmed match; the agent drafts a report, and you approve the write
...
The agent wants to run `save_report_draft`:
  title: OpenAI provider selected but API key is missing error
...
No confirmed match. The agent named #717 (its confidence: high),
but #717 repeats no phrase from your error, so treat it as a lead, not an answer.
...
Draft saved: reports/drafts/20261214-145822-openai-provider-selected-but-api-key-is-missing-error.md
(the agent's save_report_draft call, approved by you).
Review it, then file it yourself: nothing is posted anywhere.
```

On a laptop model an answer takes 1 to 3 minutes and 7 to 15 model calls; the receipt shows
where they went.

## For judges: try it in 60 seconds

No model and no key needed for this part. After `uv sync` fetches the dependencies, only
`repro_1` touches the network:

```bash
uv sync --extra dev
uv run starter init --offline
uv run starter explain --profile offline --offline-issues "ValueError: Session 'cli-run' belongs to target 'api-user', not 'cli-user'"
uv run pytest -q        # the offline suite, about 7 s
make repros             # re-checks the nine offline upstream repros (repro_1 makes two small requests)
```

Pinned to OpenMinion 0.1.26. Also checked on 0.1.27 (Dec 17): the 85 tests and the offline
first run pass, and all nine offline repros still reproduce.

With Ollama and `llama3.1:8b` (the model we tested, a 4.9 GB download), the real thing takes
1 to 3 minutes per answer: `make setup`, `make doctor`, `make demo`. Without them, read the
recorded run in [runs/2026-12-16-take3](runs/2026-12-16-take3/) or watch it in the video.

## Quickstart

Needs Python 3.11+, [uv](https://docs.astral.sh/uv/) and, for the `local` profile,
[Ollama](https://ollama.com) with one tool-calling model.

```bash
git clone <this repo> && cd cortensor-starter
ollama pull llama3.1:8b       # the model we tested, 4.9 GB
make setup                    # uv sync + starter init
uv run starter doctor
uv run starter explain "ValueError: Session 'cli-run' belongs to target 'api-user', not 'cli-user'"
```

No model at all? `uv run starter init --offline` and `uv run starter explain --profile offline --offline-issues "..."`
run the whole flow on OpenMinion's echo provider and the bundled tracker snapshot.

## Commands

| Command | What it does |
|---|---|
| `starter init [--model TAG] [--force] [--keep-window]` | Builds `.starter/home/.openminion/agents.json` with `openminion config init`, then adds the four profiles. In-process runtime, no daemon. If the local model would run on Ollama's default 4,096-token window, creates and uses a `<model>-ctx8k` variant (same weights, no download; `ollama rm` removes it). |
| `starter doctor [--offline] [--json]` | First-run checks, each with a fix and an upstream issue link. No model is called. |
| `starter explain "<error>" [--profile P] [--model M] [--yes]` | The example agent. `-` reads the error from stdin. `--model` runs another model on the same route for one run, for example `--profile portal --model gemma4` (doctor lists the Portal models your key can use). When OpenMinion stops a turn, it prints the cause from OpenMinion's own records. |
| `starter receipts [--last N] [--json]` | What each turn cost: route, model, model calls by purpose, tokens, time, run and request ids, approvals. |
| `starter trial` | One keyless request to the public Cortensor router's trial route (1 per 15 minutes). Ours on Dec 14 and Dec 17 both timed out (HTTP 504 after about 300 s). |

## Profiles

| Profile | Route | Needs | Notes |
|---|---|---|---|
| `offline` | OpenMinion echo provider | nothing | Wiring checks and CI. No model, no network. |
| `local` | Ollama on your machine | a pulled tool-calling model | Picks `llama3.1` (tested) when pulled, else Gemma 4 (not yet run locally), else the best tool-calling family it finds. Runs it with an 8,192-token window ([#725](https://github.com/openminion/openminion/issues/725)). Timeout 300 s ([#898](https://github.com/openminion/openminion/issues/898)). |
| `portal` | Cortensor Portal, OpenAI-compatible | `CORTENSOR_API_KEY`, a free key from [portal.cortensor.network](https://portal.cortensor.network) | Stores only the env var name. Doctor checks the key, lists the models it can use, and shows Portal's live completion rate. |
| `router` | Your Cortensor router node | `CORTENSOR_ROUTER_URL`, `CORTENSOR_SESSION_ID` | Doctor refuses a missing session (OpenMinion would use session 1, [#1133](https://github.com/openminion/openminion/issues/1133)). Not yet run: we have no node. |

The default agent is always one that can start (`local`, else `offline`): a key-less Portal
default would stop every agent from starting ([finding 2](upstream/FINDINGS.md)).

To keep the key out of your shell history, put `CORTENSOR_API_KEY=...` in `.env` (gitignored)
and run `uv run --env-file .env starter doctor`. Questions go to the
[Cortensor Discord](https://discord.gg/gPHh6wtZyK), the invite on cortensor.network: the
`discord.gg/cortensor` link on the Hackathon #5 docs and DoraHacks page returned "Unknown
Invite" on Dec 14.

## What `starter doctor` checks

| Check | Catches | Upstream |
|---|---|---|
| OpenMinion version | not the pinned 0.1.26 | |
| Project config | missing config, daemon process mode | [#603](https://github.com/openminion/openminion/issues/603) |
| OpenMinion daemon | a daemon still listening on 127.0.0.1:18789 | [#603](https://github.com/openminion/openminion/issues/603) |
| Proxy settings | bracketed IPv6 entries in `NO_PROXY` | [#834](https://github.com/openminion/openminion/issues/834) |
| Ollama and local model | Ollama down, configured model not pulled, model without tool calling | |
| Ollama context window | a local model on Ollama's default 4,096 tokens, which silently cuts the start of OpenMinion's act calls (measured 4,366 to 4,468 tokens) | [#725](https://github.com/openminion/openminion/issues/725) |
| Portal key | missing or rejected key (keeps the request id) | |
| Portal health | today's completion rate, times the model calls your turns really make | [#888](https://github.com/openminion/openminion/issues/888) |
| Router profile | URL without a session, session 1, the public trial's limits | [#1133](https://github.com/openminion/openminion/issues/1133) |
| GitHub API | search quota left for the example agent | |

## The example agent and the SDK workflow

`starter explain` answers the question every builder asks after an error: "is this me, or a
known bug?"

1. **Search, in plain code.** `issues.py` searches OpenMinion's tracker (GitHub search API; a
   bundled snapshot of 381 issues when offline or rate-limited) and prints the closest issues at
   once. No model yet.
2. **Check turn.** `workflows.py` runs an OpenMinion `Agent` on the chosen profile with one
   tool from `tools.py`: `read_issue`, declared `@tool(min_scope="READ_ONLY", idempotent=True)`
   so it runs without asking. It returns the issue as short fields (the opening, the error
   lines it quotes, the lines on what works or fails), because OpenMinion cuts each string in
   a tool result at 1,200 characters. The agent answers in six labeled lines (known, issue,
   confidence, summary, workaround, next step). `Agent.run_stream` shows each phase live.
3. **Check in code.** The answer is parsed into a pydantic `Verdict` (`prompts.py`). Every
   issue number in it must come from a tool result; an answer given without reading is retried
   once in a fresh session. The match is strong only when the issue repeats a phrase of your
   error, whatever confidence the model claims. When the issue itself reports a suggested flag
   failing, the answer quotes that row and the issue's own working row next to it. A prose
   answer gets one request for the six lines, in the same session.
4. **Draft turn, when nothing is confirmed.** A second agent continues the same session with
   one tool, `save_report_draft`. It is a plain `@tool`, so OpenMinion's action policy asks
   first: the starter's `approval_callback` shows you the draft and waits for y/N. If the model
   writes the report in its reply instead, it is asked once to call the tool, then you are
   offered that text, behind the same approval. The tool adds the versions, platform and the
   error as pasted, so the model never guesses them.
5. **Receipts.** `receipts.py` turns each turn's `AgentRunResult.stats` and `.metadata` into
   one JSON line: model calls by purpose, tokens, time, run and request ids, approvals, errors.

Why it is shaped this way (search in code, one tool per turn, labeled lines instead of JSON,
no `forced_tools`) is in [What We Learned](WHAT_WE_LEARNED.md), with the runs that decided it.

## Make it yours

The example is one workflow. To build your own agent on the same base:
- `src/cortensor_starter/tools.py`: replace the tools. Read-only lookups get `min_scope="READ_ONLY"`; anything that writes stays a plain `@tool` so it goes through your approval callback.
- `src/cortensor_starter/prompts.py`: your instructions and your reply model.
- `src/cortensor_starter/workflows.py`: your flow. Keep the receipt and the citation check.
- Profiles, doctor, receipts and the runtime wrapper need no changes.

## Findings for OpenMinion and Cortensor

Building this turned up five new problems and fresh evidence on six known ones, most with a
script that shows it. `make repros` re-checks the offline ones (exit 0 means it still reproduces):

```
reproduced      repros/repro_1_trial_route_rewrite.py
reproduced      repros/repro_2_keyless_default_agent.py
reproduced      repros/repro_3_output_type_drops_stats.py
reproduced      repros/repro_4_freshness_message.py
reproduced      repros/repro_5_process_mode_fallback.py
reproduced      repros/repro_6_json_final_answer.py
reproduced      repros/repro_7_ollama_no_num_ctx.py
reproduced      repros/repro_8_tool_result_cut.py
reproduced      repros/repro_9_tool_string_arg_decoded.py
```

The fifth new one needs a Portal key: `make repro-portal` sends OpenMinion's own closure-judge
request to Portal three times. On Dec 15 every judge call on `oss-20b` got HTTP 502 (5 of 5
across two agent runs and the repro: 4 said the model's tool arguments did not match the
schema, 1 was a router error), and OpenMinion then voids the whole turn. `gemma4` returned a
valid verdict in 2 of 3 tries; the third timed out (finding 11).

Filed on Dec 17 as [openminion#1253](https://github.com/openminion/openminion/issues/1253),
[#1254](https://github.com/openminion/openminion/issues/1254),
[#1255](https://github.com/openminion/openminion/issues/1255),
[#1256](https://github.com/openminion/openminion/issues/1256) and
[#1257](https://github.com/openminion/openminion/issues/1257), with our evidence added to
[#724](https://github.com/openminion/openminion/issues/724#issuecomment-7808010031),
[#1087](https://github.com/openminion/openminion/issues/1087#issuecomment-7808019727) and
[#725](https://github.com/openminion/openminion/issues/725#issuecomment-7808028963). The reports, the
evidence and the duplicate searches are in [upstream/FINDINGS.md](upstream/FINDINGS.md); how each one shaped the starter is in
[What We Learned](WHAT_WE_LEARNED.md).

## Tests and CI

`make test` runs the offline suite: doctor checks against a mocked network, config generation
through the real `openminion config init`, receipts, the citation check, and the whole explain
flow on the echo provider. No model, no network. CI runs it on Python 3.11 and 3.12, then runs
`init`, `doctor`, `explain` and `receipts` offline. `make live` runs the live tests against your
local model.

## Layout

```
src/cortensor_starter/        cli.py, preflight.py, profiles.py, workflows.py, tools.py, prompts.py,
                              receipts.py, issues.py, portal.py, ollama.py, trial.py, runtime.py
src/cortensor_starter/data/   openminion_issues.json (tracker snapshot), cortensor_notes.json
repros/                       one script per upstream finding; exit 0 means it reproduced
upstream/FINDINGS.md          the findings, as filed upstream, with the duplicate searches
runs/2026-12-16-take3/        the recorded run from the video: transcript, receipt, model calls
BUILD_LOG.md                  every measurement, with its date and time
scripts/refresh_issue_snapshot.py
tests/
```

## License

MIT. Built for Cortensor Hackathon #5 on `openminion==0.1.26`.
