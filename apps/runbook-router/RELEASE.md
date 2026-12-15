# RELEASE — v0.1.0

First working release of runbook-router (Field Manual).

## Contents

- `runbook-router ingest | ask | bench | selftest | ledger | validate | doctor`
- Deterministic citation validator: heading must exist, quote must sit inside that
  heading's section of that exact version, otherwise the answer is downgraded.
- Policy refusal layer with an explicit `refused_by` record for every refusal.
- Capture proxy that records the outgoing request body and detects runbook markers.
- Fixed evaluation set (26 items) with s3/s8/s20 conditions and a results table per variant.
- 20 sample runbooks and 5 synthetic long runbooks used only for measurements.

## Verification at release

```
$ runbook-router validate
OK: dataset matches runbooks (20 runbooks, 26 items)
$ runbook-router selftest
 - dataset: 20 runbooks, 26 items
 - fixture bench s20: 26/26 items passed
 - citation validation: 0 hallucinated citation(s)
SELFTEST OK
$ pytest -q
112 passed in 42.64s
```

## Live-model verification (2026-12-15)

```
$ export RR_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
$ export RR_MODEL=gemini-3.5-flash-lite RR_API_KEY=…
$ runbook-router bench --provider openai --conditions s3,s8,s20 --out bench/results/gemini-k2
| s3 | 3 | 9 | 5/5 | 5/5 | 0/9 | 4/4 | 0/5 | 0/9 | 1490 |
| s8 | 8 | 21 | 11/11 | 10/11 | 0/21 | 10/10 | 0/11 | 0/21 | 975 |
| s20 | 20 | 26 | 14/14 | 13/14 | 0/26 | 12/12 | 0/14 | 0/26 | 1260 |
```

A second pass and the failure text are in `bench/results/gemini-k2-run2/`; the
run-to-run difference is documented, not averaged away (FINDINGS F6).

## Known limitations

- The fixture backend is deterministic and was developed against this catalog; its
  26/26 is a pipeline check, not a model-quality number.
- The live-model pass answers 55/56 (pass 1) and 53/56 (pass 2) items: the residual
  failures cite a real sentence that does not answer the question (Q06, Q12), and the
  scorer treats them as misses (FINDINGS F6).
- `openminion.Agent` with skills selected can return a narrative (`[act] closure
  judgment unavailable`) instead of the typed answer; the app records a refusal
  with that reason (FINDINGS F5).
- `skill list --json` exposes no content digest, so drift detection needs the local
  ledger (FINDINGS F4).
