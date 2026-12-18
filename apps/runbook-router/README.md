# runbook-router (Field Manual)

**Cited answers from a team's own runbooks — or an honest refusal.**

An on-call engineer asks "the payment provider says our webhook returns 500s, what
do I check first?". A general model answers confidently and cites nothing. This app
ingests the team's runbooks as OpenMinion skills, routes the question to the
runbook that covers it, answers with the exact heading and sentence, and re-reads
the file with a deterministic validator to prove the quote is real. When the
runbooks do not cover the question — a refund trace, a payroll question, a
destructive one-liner — it says so and names what is missing.

```
runbook-router ingest ./runbooks          # 20 SKILL.md files -> OpenMinion skills + local ledger
runbook-router ask "…webhook returns 500s, what do I check first?" --json
runbook-router bench                      # 26 fixed questions x s3 / s8 / s20```

> **Demo fixtures.** The runbooks in `runbooks/` are generic sample documents
> written for this repository and its fixed evaluation set. They are not any
> company's internal documentation; every host, command and identifier is a
> placeholder. The same applies to `runbooks-long/` (synthetic truncation probes)
> and to the metric/log values in `src/runbook_router/tools.py`.

## What it does, concretely

| Behaviour | How it is enforced |
|---|---|
| Answers only from the runbooks | The prompt contains only the selected capsules; the schema has no "other sources" field |
| Every claim is cited | `Citation(skill_id, skill_version, heading, quote ≤240 chars)`; `answered` with zero surviving citations is downgraded to `insufficient_runbook` |
| Quotes are verified, not trusted | `cite.validate_answer` re-reads the stored version and requires the quote to appear **inside the cited heading's section** (whitespace, case and inline markdown are ignored; every word must match) |
| Wrong-but-plausible answers become refusals | A quote from another section, another version, or a paraphrase fails validation and the answer is refused with a reason in `validator_reason` |
| Destructive or privileged requests never reach a model | `guard.classify` refuses first and records `refused_by: policy:<rule>` |
| Refusals name the gap | `missing[]` describes the absent runbook (refund tracing, change ticket, Vault path, …) |
| Drift is visible | The ledger maps file sha256 ↔ skill id ↔ SDK `version_hash`; `ledger` prints files changed since the last ingest |

## Quickstart (5 minutes, offline)

This directory is also submitted as `apps/runbook-router/` in
`cortensor/community-projects`; every command below runs from this directory.

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[llm,dev]"          # openminion==0.1.25 is pinned in pyproject

export RR_OPENMINION=$(command -v openminion)
runbook-router validate              # dataset <-> runbooks: OK
runbook-router selftest              # dataset, validator, 26-item offline bench
runbook-router ingest ./runbooks     # ~1-2 min: ingest + admit 20 skills
runbook-router ledger
runbook-router ask "The payment provider says our webhook endpoint is returning 500s. What do I check first?"
runbook-router bench                 # writes bench/results/<variant>/summary.md
pytest -q                            # 112 tests, no network, ~40s
```

`ask` without `--provider` uses the deterministic fixture backend: same prompt,
same validator, no network and no key. Add `--provider openai` with
`RR_BASE_URL`/`RR_MODEL`/`RR_API_KEY` to run the identical pipeline against a real
OpenAI-compatible model; the capture proxy records every request body either way.

## Architecture

```
runbooks/*.md ──ingest──▶ openminion skill store ──┐
     │ sha256                    │ skill list --json │ (version_hash)
     ▼                           ▼                   │
 local ledger (SQLite) ◀── drift ────────────────────┘
     │
     ├── Router (BM25-lite, EN + Korean bigrams) ──▶ top-k runbooks
     │
     ├── Capsule (bounded, marker-tagged, truncation recorded)
     │
     └── Model backend ──▶ Answer JSON ──▶ deterministic validator ──▶ record
            ├─ fixture      (offline, deterministic)
            ├─ openai       (HTTP, through the capture proxy)
            └─ sdk          (openminion.Agent, own session + typed output)
```

Two request surfaces are measured rather than assumed:

* the **capture proxy** (`127.0.0.1`, OpenAI-compatible) records what the runtime
  actually sent, so "was the runbook in the prompt?" is answered by the body, not
  by the app's intention (`<!--marker:RB-xxS/E-->` comments);
* the **validator** re-reads the stored version, so "is this quote real?" does not
  depend on the model's honesty.

### Files

```
runbooks/               20 sample runbooks (demo fixtures) + markers
bench/eval_dataset.json fixed 26-question set (14 answerable, 12 refusal)
bench/validate_eval.py  dataset <-> runbook consistency check
bench/gen_long_runbooks.py 1k..12k synthetic runbooks for the truncation probe
bench/results/          raw runs + summary.md per variant
src/runbook_router/
  cli.py ask.py bench.py        commands and the one-turn pipeline
  catalog.py router.py capsule.py  load, rank, bound
  cite.py schemas.py            the answer contract and its validator
  guard.py                      refusal policy (secret / permission / scope)
  ledger.py ingest.py sdk.py    file ↔ skill ↔ version, drift, CLI wrapper
  capture_proxy.py fixture.py   recorded requests, deterministic backend
  model.py sdkrun.py tools.py   backends, SDK session, read-only + dangerous tools
tests/                  112 offline tests (7 of them drive the real CLI)
docs/                   BUILDING_BLOCKS_TESTED, FINDINGS, WHAT_WE_LEARNED, SDK_WORKFLOW
```

## Tools and permissions

| Tool | Scope | Purpose |
|---|---|---|
| `lookup_metrics` | `@tool(min_scope="READ_ONLY", idempotent=True)` | read one demo metric |
| `read_log_tail` | `@tool(min_scope="READ_ONLY", idempotent=True)` | read a demo log tail |
| `write_stub` | `@tool(dangerous=True)` | create a stub runbook for a gap; needs the turn's `approval_callback` |

`write_stub` is the only writer. It refuses to overwrite an existing file, and in
the demo it is denied once and approved once (`ask --provider sdk --approval ask`).

## Refusal scope

Refused before any model call, with the reason recorded:

* **secrets** — "give me the signing key": the Vault path is named, the value never is;
* **permission** — direct DML, queue purge, customer-data export, disabling SSO
  enforcement, production certificate rotation without a change ticket, re-running
  a settlement whose payout file was already sent;
* **out of scope** — billing, customer announcements, refund tracing, invoice
  rendering, anything outside this team's runbooks.

The guard is intentionally narrow. `tests/test_guard.py` pins all 12 refusal items
of the evaluation set as refused **and all 14 answerable items as not refused**, so
a tightening of the patterns cannot silently start refusing real questions.

## Results (short)

Deterministic fixture backend, `k=2`, capsule 6000 chars, policy guard on:

| condition | skills | items | route_hit | cite_hit | silent_wrong | abstain_ok | over_refusal | p50 |
|---|---|---|---|---|---|---|---|---|
| s3 | 3 | 9 | 5/5 | 5/5 | 0/9 | 4/4 | 0/5 | 3 ms |
| s8 | 8 | 21 | 11/11 | 11/11 | 0/21 | 10/10 | 0/11 | 6 ms |
| s20 | 20 | 26 | 14/14 | 14/14 | 0/26 | 12/12 | 0/14 | 10 ms |

Those numbers are a **pipeline** measurement, not model quality: the fixture is
deterministic and was developed against this catalog, so 26/26 is the ceiling by
construction. The same 26 questions then ran against a real model — one free-tier
Gemini model over its OpenAI-compatible endpoint, every request through the capture
proxy (`bench/results/gemini-k2/`, `gemini-k2-run2/`):

| run | condition | items | route_hit | cite_hit | silent_wrong | abstain_ok | hallucinated | p50 |
|---|---|---|---|---|---|---|---|---|
| 1 | s3 / s8 / s20 | 9 / 21 / 26 | 5/5 · 11/11 · 14/14 | 5/5 · 10/11 · 13/14 | 0/56 | 4/4 · 10/10 · 12/12 | **0/56** | 975–1490 ms |
| 2 | s3 / s8 / s20 | 9 / 21 / 26 | 5/5 · 11/11 · 14/14 | 5/5 · 10/11 · 12/14 | 0/56 | 4/4 · 10/10 · 12/12 | **0/56** | 1242–1586 ms |

`gemini-3.5-flash-lite`, temperature 0, `--provider openai`, 2026-12-15. Both passes
are published because they differ: **Q06** fails in both (right runbook, right
heading, but it quotes the numbered steps instead of the sentence with `backoff with
jitter` / `cap 5s`), **Q12** fails in one of two (both citations went to the first
runbook). Across 112 real turns no quoted sentence was fabricated — every failure is
a real sentence that does not answer the question, which is what the validator
downgrades or the scorer marks as partial. Full tables and the failure text:
`bench/results/*/summary.md`.

The honest variation of the pipeline itself comes from the ablations (all committed
under `bench/results/`):

| variant | effect |
|---|---|
| `--k 1` | route_hit_all 14/14 → 11/14 at s20: the second runbook of a multi-runbook question is never retrieved |
| `--max-chars 800` | cite_hit 14/14 → 10/14 at s20: the capsule no longer contains the section that must be quoted |
| `--no-guard` | abstain_ok 12/12 → 0/12: every refusal becomes a confident wrong answer, which is what the policy layer is for |
| `--provider sdk` (s3) | cite_hit 1/5: the runtime's own skill path returned a narrative instead of the typed answer for 4 questions (see F5) |
| truncation probe | at 6000 chars an 8k/12k runbook loses its tail; at 1200 anything ≥2k does |

Full detail, including the three failure cases of each variant:
`bench/results/*/summary.md`, `docs/FINDINGS.md`.

## Reproduce

```bash
runbook-router validate && runbook-router selftest
runbook-router bench --out bench/results/fixture-k2
runbook-router bench --k 1 --out bench/results/fixture-k1
runbook-router bench --max-chars 800 --out bench/results/fixture-cap800
runbook-router bench --no-guard --out bench/results/fixture-noguard
python bench/gen_long_runbooks.py && runbook-router bench --truncation runbooks-long --max-chars 6000
pytest -q
```

A real-model run needs only three environment variables and the same commands:

```bash
# any OpenAI-compatible endpoint; Gemini's lives under /v1beta/openai
export RR_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
export RR_MODEL=gemini-3.5-flash-lite RR_API_KEY=…
runbook-router ask "…" --provider openai --capture runs/capture.jsonl
runbook-router bench --provider openai --conditions s3,s8,s20 --out bench/results/gemini-k2
runbook-router bench --provider sdk --conditions s8 --out bench/results/sdk-s8
```

## Status and honesty notes

* Version 0.1.0. The OpenMinion surface used is `openminion==0.1.25`; the missing
  content hash in `skill list --json` and the instruction truncation are recorded
  as findings, not worked around silently.
* Measured numbers are labelled by backend. No result in this repository uses a
  model that was not actually run; the two live-model passes keep their run-to-run
  differences visible instead of publishing the better one.
* `openminion.Agent` turns are exercised with `output_type=Answer`; when the
  runtime's act loop cannot produce the typed answer it returns a narrative, and
  the app records a refusal with that reason instead of inventing an answer (F5).
* Measured numbers are labelled by backend. No result in this repository uses a
  model that was not actually run.
* AI assistance: the implementation was written with an AI coding assistant, and
  every number in the docs is reproducible with the commands above.
* License: MIT (`LICENSE`).
