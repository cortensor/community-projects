# MinionTest

[![CI](https://github.com/Cezar-Tosta/miniontest/actions/workflows/ci.yml/badge.svg)](https://github.com/Cezar-Tosta/miniontest/actions/workflows/ci.yml)

**A spec-first test-writing agent built on the OpenMinion 0.1 Python SDK.**
It tests what your code *promises* (its docstrings), not what it happens to do, so it can find bugs
instead of writing tests that lock them in.

Built for **Cortensor Hackathon #5** (OpenMinion 0.1 Python SDK).

**Demo video (3–4 min):** https://youtu.be/CaOwwH-BJQA

Abridged output of a real run (OpenAI gpt-4.1-mini):

```text
$ uv run python -m miniontest examples/pricing.py
[1/4] WRITE  agent reads examples/pricing.py and drafts test_pricing.py
  [approval] write_test_file wants to write tests/test_pricing.py   Approve? [y/N] y
[2/4] RUN    pytest tests/test_pricing.py
       -> 8 passed, 4 failed ['test_shipping_cost_free_and_paid', ...]
[3/4] TRIAGE agent classifies 3 failure(s)
[3b]   FIX    round 1: agent corrects 1 test(s)      (approval shown, test rewritten)
[2/4] RUN    pytest tests/test_pricing.py
[4/4] REPORT
 SUSPECTED SOURCE BUGS:
   - test_shipping_cost_free_and_paid: The function shipping_cost returns 9.9 instead of 0.0 for a
     subtotal of exactly 100.00, contradicting the spec that shipping should be free for orders of
     100.00 or more.
```

## Why

Ask an LLM to "write tests for this file" and it usually reads the implementation and writes tests that
agree with it, bugs included. In an early version we watched `gpt-4.1-mini` write
`assert shipping_cost(100.0) == 9.90` for a function documented as *"free shipping for orders of 100.00 or more"*.

MinionTest removes the implementation from the model's view and makes **pytest, not the model**, the source of truth.

## Results

The benchmark has four example modules with one seeded defect each, covering four kinds of bug a code-reading test
would accept: a wrong boundary, a missing step, a wrong order and a broken error contract. Versions v2–v5 used the
first two modules. Each version runs 5 times per module with OpenAI `gpt-4.1-mini`. Scoring is **objective**: every reported bug is re-checked against an *oracle* copy of the module
with the defect fixed (`bench/oracle/`).

| version | change | success | found seeded bug | false positives |
|---|---|---|---|---|
| v2 | spec-only writing + respect SDK size limits | 3/10 | 8/10 | 8 |
| v3 | + skeptical VERIFY agent | 3/10 | 5/10 | 3 |
| v4 | + one assert per test | 5/10 | 7/10 | 2 |
| v5 | + code-enforced docstring-example guard | 6/10 | 9/10 | 3 |
| v6 | + quote grounding, documented-exception guard; 4 modules | 14/20 | 16/20 | 2 |
| **v7** | **+ import guard on fixes** | **16/20** | **19/20** | **3** |

*Success = found the seeded bug with zero false positives.* In v6, the two new modules (billing, grades) scored 4/5
each with 0 false positives; the two original modules scored the same as in v5, within noise. v7 found the seeded bug
in 19 of 20 runs; with 5 runs per module, most of the change from v6 is within noise (see the summary). Full table,
per-module numbers and what each change taught us: [`bench/SUMMARY.md`](bench/SUMMARY.md). Raw data: `bench/results.jsonl`.

## How it works

```text
            ┌──────────────────────── Python orchestrator (miniontest/pipeline.py) ───────────────────────────┐
module.py → │ WRITE (agent)  →  RUN (pytest)  →  TRIAGE (agent)  →  VERIFY (agent)  →  FIX (agent)  →  REPORT │
            │ read_spec          source of        get_failure        get_failure       get_failure            │
            │ write_test_file*   truth            submit_verdicts    submit_verdicts   replace_test_function* │
            └─────────────────────────────────────────────────────────────────────────────────────────────────┘
                                                          * write tool: needs human approval
```

| step | who | what |
|---|---|---|
| **WRITE** | agent | Sees **only signatures and docstrings** (`read_spec`), writes one pytest file, one assert per test. |
| **RUN** | code | Runs pytest. Only these numbers reach the report. |
| **TRIAGE** | agent | For each failing test: `test_bug`, `source_bug`, or `spec_gap` (docstring is silent). |
| **VERIFY** | agent | A skeptical second agent recomputes every claimed `source_bug` from the docstrings. |
| **FIX** | agent | Rewrites **only** the tests judged wrong, one function at a time, then RUN again (max 2 rounds). |
| **REPORT** | code | pytest numbers, suspected source bugs, spec gaps. Optional JSON (`--json`). |

**Guarantees enforced in code, not prompts:**
- the writer never sees the implementation;
- every file write goes through OpenMinion's approval callback (`--yes` to auto-approve);
- writes are restricted to `tests/test_*.py`; replacements must still parse;
- **a fixer cannot change a documented `input -> output` example** to make a test pass; the edit is rejected and
  the test is reported as a source bug;
- **every `test_bug` / `source_bug` verdict must quote the docstring word for word**; a verdict that cites
  text not in the docstrings (we saw a verifier invent *"over 100.00"*) is rejected, and if no agent can
  ground its verdict the test is listed under *needs human review* instead of being "fixed";
- **a documented exception that is not raised is a source bug**: pytest's `DID NOT RAISE ValueError` plus a
  docstring that says "Raises ValueError" settles it, whatever the agents say. Both agents got this wrong on
  `examples/grades.py`;
- **a fix cannot add an import that does not resolve**: the module is looked up without importing anything, and a
  replacement like `from grades import parse_percent` (instead of `examples.grades`) is rejected. This is what
  broke the v6 grades miss (see [`bench/SUMMARY.md`](bench/SUMMARY.md)). In v7, grades found the bug in 5/5 runs and
  none of the 20 kept test files has an unresolved import;
- a test that still fails after the last fix round is listed under *needs human review*; it is never dropped;
- every step's result is checked by code (file written, verdicts cover every failing test), never taken from the
  model's final text.

## OpenMinion SDK workflow

Every agent step is a fresh, short `Agent.run`:

```python
from openminion import Agent, tool

@tool(min_scope="READ_ONLY", idempotent=True)   # runs without confirmation
def read_spec(path: str) -> str: ...

@tool                                            # bare @tool = write -> approval_callback
def write_test_file(filename: str, content: str) -> str: ...

with Agent(instructions=WRITE_INSTRUCTIONS,      # kept < 560 chars (see F11)
           tools=[read_spec, write_test_file],
           name="miniontest-write",
           session_id=f"miniontest-write-{uuid}") as agent:
    result = agent.run("Write tests for examples/pricing.py",   # one short line (see F5)
                       approval_callback=approve, timeout_seconds=240)
```

Building blocks used: `Agent`, `@tool` (read-only and write scopes), `approval_callback`, sessions,
`ProviderError` codes (rate-limit and network retries), `result.metadata` (LLM calls, tokens), and the CLI
(`setup`, `doctor`) with two providers (Groq, OpenAI). Probed but not shipped: `output_type`, `forced_tools`.

## Building Blocks Tested

| block | status | notes |
|---|---|---|
| `@tool` read-only vs write + `approval_callback` | ✅ works | clean human-in-the-loop gate |
| tool calling (OpenAI gpt-4.1-mini) | ✅ works | within the size limits below |
| CLI `setup` / provider switching | ✅ works | ⚠️ Groq preset recommends an unavailable model (F1) |
| `Agent(instructions=...)` | ⚠️ limited | **silently cut at ~600–900 chars** (F11) |
| tool results | ⚠️ limited | **silently cut at 1200 chars per string** (F12) |
| entry step / task context | ❌ flaky | hidden `task_update` schema/validator mismatch aborts turns (F5) |
| execution loop / closure judge | ⚠️ flaky | stops before required final tool; may claim unverified success (F9, F10) |
| `output_type` | ⚠️ fragile | parses final prose only (F8) |
| `forced_tools` | ✅ works | probed; not the cause of F11 |
| retries / errors | ⚠️ | no 429 backoff (F7); 404 treated as transient and retried (F2); org id leaked in errors (F6) |
| `doctor` | ⚠️ | noisy output (F3) |
| memory, skills, subagents/handoffs, scheduling, Cortensor Portal | — not tested | out of scope for this workflow; no Portal access |

**12 findings with repros, SDK file paths and evidence: [`FINDINGS.md`](FINDINGS.md).**
Actionable product feedback: [`WHAT_WE_LEARNED.md`](WHAT_WE_LEARNED.md).
Reported upstream on openminion/openminion: [#1019](https://github.com/openminion/openminion/issues/1019) (F1/F2), [#1020](https://github.com/openminion/openminion/issues/1020) (F6), [#1021](https://github.com/openminion/openminion/issues/1021) (F10), [#1022](https://github.com/openminion/openminion/issues/1022) (F4); F5 root-cause data added to [#719](https://github.com/openminion/openminion/issues/719). F11, F12 and F7 were already tracked as #811, #790 and #717.
Maintainer triage (2026-12-07) confirmed the core defect in #1019–#1022 and the F5 schema/validator distinction in #719; follow-ups (to 2026-12-09) re-checked #1021 and #1022 independently on current `dev`. Upstream fixes are on hold, so the workarounds stay (see [Upstream status](FINDINGS.md#upstream)).

## Setup

Requires Python 3.13 and [uv](https://docs.astral.sh/uv/).

```bash
git clone <this repo> && cd miniontest
uv sync

# PowerShell: $env:OPENAI_API_KEY = "sk-..."      bash: export OPENAI_API_KEY=sk-...
uv run openminion setup --provider openai --model gpt-4.1-mini --no-chat --check-provider
```

Groq works too: `--provider groq --model openai/gpt-oss-120b` with `GROQ_API_KEY`. On the free tier, expect
rate-limit waits (handled automatically, see F7). `uv run python scripts/list_models.py groq` lists your models.

## Run

```bash
uv run python -m miniontest examples/pricing.py            # interactive approvals
uv run python -m miniontest examples/inventory.py --yes    # auto-approve writes
uv run python -m miniontest examples/pricing.py --json report.json
```

| flag | purpose |
|---|---|
| `--yes` | auto-approve test file writes |
| `--json PATH` | save the report as JSON |
| `--dump-http` | save every model request/response body to `.debug/` (no headers, no API key) |
| `--trace-task-update` | print the SDK's hidden `task_update` sidecar and why it is rejected (F5) |
| `--verbose` | show OpenMinion INFO logs |
| `--record DIR` | save this run's model responses for offline replay |
| `--replay DIR` | replay a recorded run offline: no key, no network (implies `--yes`) |

Exit code: `0` all green, `3` failures or suspected bugs remain, `1` provider or agent error.

## Try it without an API key

`demo/pricing/` holds one real run recorded on 2026-12-08 (gpt-4.1-mini, openminion 0.1.25). Replaying it needs no
key, no `openminion setup` and no network:

```bash
uv sync
uv run python -m miniontest examples/pricing.py --replay demo/pricing
```

Only the model's answers come from the recording (24 responses, local paths and account ids removed). Everything
else runs for real: the OpenMinion agents and tools, the guards, the approval callback, pytest on the written test
file. It ends with the same report as the live run, the seeded `shipping_cost` boundary bug, in about 10 seconds
(exit code 3: a suspected bug remains). Any other HTTP request is blocked. If the code no longer makes the same
model calls in the same order, the replay stops with "out of sync" instead of printing a wrong report.

Record your own with `--record DIR` (needs a key; requests are not saved, only a fingerprint of each: the tools
offered and the message count).

## Reproduce the results

```bash
uv run pytest unit_tests -q                           # 36 offline tests, no model calls (also run by CI)
uv run python scripts/bench.py --runs 5 --label mine  # benchmark + oracle scoring (~10 min, ~1M tokens)
uv run python probes/probe_context.py --sweep         # F11: where instructions start getting cut
uv run python probes/probe_context.py --dump          # F11: capture the actual request bodies
```

A benchmark run costs ~90k tokens (≈33 LLM calls) on gpt-4.1-mini.

## Repository layout

```text
miniontest/            the agent
  pipeline.py          orchestrator: WRITE → RUN → TRIAGE → VERIFY → FIX → REPORT
  tools.py             @tool functions + deterministic helpers (spec extraction, guards, pytest)
  __main__.py          CLI, approval prompt, report
  debug.py             --dump-http request capture
  replay.py            --record / --replay (offline demo)
examples/              demo modules, one seeded defect each
bench/                 oracle (fixed modules), results, SUMMARY.md
demo/pricing/          one recorded run for --replay
scripts/bench.py       reproducibility benchmark
probes/                SDK probes (instructions truncation)
unit_tests/            offline tests (limits, parsing, guards)
FINDINGS.md            12 SDK findings with repros
WHAT_WE_LEARNED.md     product feedback for OpenMinion
```

## Limitations

- Assumes a module whose public functions have meaningful docstrings; no docstring, no spec.
- The example guard only understands `input -> output` examples for one-argument functions. In v7 this cost a
  billing run: a fix changed the documented `split_bill(1000, 3) == [334, 333, 333]` to match the bug.
- The exception guard trusts the test's input. If a test passes a *valid* input and expects the documented
  exception, the guard reports a false source bug. The oracle counts that as a false positive in the benchmark.
- Remaining false positives come from model arithmetic and assumptions about undocumented cases; the oracle catches
  them in the benchmark, but MinionTest itself still reports them.
- ~90k tokens per run: about 7 LLM calls per `Agent.run`, most of it SDK context (F7, F11).
- Live runs were made on Windows 11. CI runs the offline unit tests on Ubuntu and Windows; macOS was not exercised.

## Dependencies and license

`openminion==0.1.25`, `pytest==9.2.0`, pinned in `pyproject.toml` / `uv.lock`. Dev tooling: `ruff` (via `uvx`).
No secrets are stored: provider keys come from environment variables, `.openminion/` and `.debug/` are git-ignored,
and provider account ids are redacted from printed errors.

AI-assisted development (Claude) was used to write this project; every design decision, finding and number
above was produced by running the code and can be reproduced with the commands in this README.

MIT License, see [`LICENSE`](LICENSE).
