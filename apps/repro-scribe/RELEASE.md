# Release Notes

## v0.4.0 - 2026-12-18
- **Dedup benchmark** (`bench/dedup/`): the duplicate decision measured on its own, on 18 real OpenMinion 0.1.27 failures (8 from
  the main benchmark, 10 new ones found on 18 Dec), labels written before any model run. Each filed case runs twice: as is, and
  with its true duplicates held out of the snapshot (`REPRO_SCRIBE_SNAPSHOT_EXCLUDE`), so "no duplicate" becomes the right answer
  while every near miss stays in the tracker. 34 runs, scored next to a keyword baseline (and the same baseline with its best
  cut-off picked in hindsight) and each model alone (`bench/dedup/score_dedup.py`).
- `--hunt-only EVIDENCE.json`: runs only the duplicate hunters of a full run (same subagents, prompt, tools, consensus) on a
  recorded `reproduce` result.
- `--pin-models`: the gateway keeps each request on the model it asked for, so a rate-limited hunter is retried on its own model
  and the two consensus votes stay independent. `--upstream-timeout` sets the per-attempt read timeout.
- The writer's request is kept under OpenMinion's 12,000-character limit for a new task (finding F15, upstream #804): search
  results are trimmed to number, title, URL and state.
- **Run 3 of the 9-case benchmark on the final code** (two free models, pinned): 8/8 reproduced, duplicate calls 4/4 right, no false
  duplicate on the two unfiled bugs, 0 of 9 reports rejected (run 1: 3 of 9). Portal dedup run of 18 Dec with every request id.
- Tests 29 → 33, all offline, on 0.1.23 and 0.1.27.

## v0.3.0 - 2026-12-18
- **Benchmark on real failures** (`bench/`): 9 cases on OpenMinion 0.1.27 (6 already filed, 2 not filed anywhere, 1 control that does
  not fail), hand-labelled ground truth (`bench/truth.json`), a frozen snapshot of all 464 OpenMinion issues
  (`repro_scribe/fixtures/openminion-issues-2026-12-18.json`, `--issues-snapshot bundled`) so every rerun searches the same tracker,
  a runner (`bench/run_bench.py`) and a scorer (`bench/score.py`). Results: `bench/RESULTS.md`; every run's traces and ledger in `bench/runs/`.
- **Evidence first, model second:** if the investigator skips `capture_environment` or `reproduce`, or its turn fails, plain Python
  runs the tool and the trace records `model_skipped`. The needs-info `Handoff` is approved only when the recorded exit code is 0.
  A duplicate hunter whose provider fails is retried up to 3 times in a fresh session, and one that never answers votes for
  nothing. If the command passes and the model forgets the handoff, the needs-info peer still writes the reporter's questions.
  The writer gets the captured environment line verbatim and retries the SDK's canned "could not safely update the task conditions"
  reply (upstream #870/#895 family) up to 3 times in fresh sessions; a run that still fails keeps its verdicts in `*.FAILED.trace.json`.
- **Any OpenAI-compatible model through the gateway** (`--backend openai --upstream-url ... --upstream-key-env ...`), with request
  pacing for free tiers (`--min-interval`) and 429 `Retry-After` honoured before the retry (OpenMinion's own retry ignores it, #717).
- `reproduce` finds `openminion` next to the interpreter when the venv is not activated (it used to fail with "not found"), writes
  output to files so a background process holding a pipe cannot hang it, and stops (and reports) processes a command leaves
  running in its throwaway directory, e.g. the daemon `openminion status tools` starts.
- **`repro-scribe-gateway`**: the Portal gateway as a standalone tool for any OpenMinion app (or any OpenAI-compatible client):
  routing, retries, circuit breaker, request-id ledger; `--upstream portal|loopback|<url>`.
- OpenMinion `>=0.1.23,<0.1.28`; tested on 0.1.23 and 0.1.27. GitHub Actions CI runs both: tests, the 13-check probe, an offline
  end-to-end run. Tests 22 → 29, all offline.
- Docs: fix PR openminion#812 is merged (27 Nov, `0d08e96`); FEEDBACK/STATUS/BUILDING_BLOCKS updated.

## v0.2.1 - 2026-11-20
- Self-check also rejects: "not reproduced" for a failing command, an environment line not from `capture_environment`, and
  "no duplicates" without a search. Found by our first complete live Portal run (F11); its real trace is a regression test.
- examples/portal-run/live2: the complete live run (report + ledger, 24 Portal request ids). Tests 22/22 offline.

## v0.2.0 - 2026-11-20
- Cortensor Portal backend through a local gateway (`gateway.py`): alias routing, retries/backoff, circuit breaker, JSONL ledger with
  Portal request ids; offline loopback model so the full pipeline runs with no key.
- Duplicate hunters as `subagent()`s with read-only tools, one per model, combined by consensus (`--consensus 2`).
- `forced_tools`, `run_stream` progress, `Handoff` to a needs-info peer, approval-gated publisher (`--approve`), MemoryBundle dedup.
- `repro-scribe probe`: 13 building-block checks (13/13 offline). Tests 7 → 20, all offline.
- Findings F5-F10 (Portal 502s with request ids, request count per turn, Handoff approval, config override, text pseudo-call, reply prefix).

## v0.1.0 - 2026-11-19
- First release for Cortensor Hackathon #5, pinned to `openminion==0.1.23`.
- Investigator agent with three tools (reproduce in a clean temp home, capture environment, search existing issues), writer agent with a
  pydantic `BugReport` output, and a deterministic self-check that rejects any report claiming more than the tools showed.
- Three real runs on the Gemini free tier (`examples/reports/`), each matched to an existing issue instead of a duplicate.
- Findings F1-F4 with standalone repros (`findings/`); F3 filed upstream as openminion#811 (assigned to us) with fix PR openminion#812.
