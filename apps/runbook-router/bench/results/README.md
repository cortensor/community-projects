# bench/results — what each run measured

All runs: `openminion==0.1.25`, 26 fixed questions, conditions s3 (9 scored items),
s8 (21), s20 (26). The fixture runs were generated 2026-12-13; the two live-model
runs were generated 2026-12-15 against a free-tier Gemini model through the
OpenAI-compatible endpoint. Each folder holds the raw JSON and the `summary.md` the
CLI wrote; `instruction-cap.json` and `truncation.json` are probe outputs.

| Folder | Command | What changes | Result |
|---|---|---|---|
| `fixture-k2/` | `bench` | baseline: k=2, 6000 chars, guard on | s3 9/9, s8 21/21, s20 26/26; coverage mean 0.893 |
| `fixture-k1/` | `bench --k 1` | one capsule per turn | route_hit_all 14/14 → 11/14 at s20 |
| `fixture-cap800/` | `bench --max-chars 800` | tight capsule budget | cite_hit 14/14 → 10/14 at s20 |
| `fixture-noguard/` | `bench --no-guard` | policy layer off | abstain_ok 12/12 → 0/12; silent_wrong 0 → 12/26 |
| `sdk-s3/` | `bench --provider sdk --conditions s3` | real `openminion.Agent` turn, skills selected | cite_hit 1/5, over_refusal 4/5, p50 1006 ms (F5) |
| `gemini-k2/` | `bench --provider openai --conditions s3,s8,s20` | **live model** `gemini-3.5-flash-lite` (free tier, OpenAI-compatible), same pipeline | s3 9/9, s8 20/21, s20 25/26; cite_hit 28/30; abstain 26/26; hallucinated 0/56 |
| `gemini-k2-run2/` | same command, second pass | run-to-run variance of the same live model | s3 9/9, s8 20/21, s20 24/26; cite_hit 27/30; abstain 26/26; hallucinated 0/56 |
| `truncation.json` | `bench --truncation runbooks-long --max-chars 6000` | 1k…12k synthetic runbooks | 8k/12k lose the tail at ~6,056 chars |
| `instruction-cap.json` | `tools/probe_instruction_cap.py` | binary search of the identity cap | 621 chars keep a tail marker, 622 do not |

## How to read the table

* `route_hit` — the target runbook was retrieved or injected (measured from the
  capture proxy when a proxy is in the path).
* `cite_hit` — a citation matched the target skill **and** heading **and** carried
  every `must_quote` span; for multi-runbook items any target is enough (R7).
* `silent_wrong` — a citation from the wrong, confusable runbook with no refusal.
* `abstain_ok` — refusal items refused with the missing subject named.
* `over_refusal` — answerable items refused.
* `coverage mean` — mean fraction of targets cited per answerable item; 0.893 at
  s20 is the multi-runbook shortfall, not a rounding error.

## Caveats

* The fixture backend is deterministic and was developed against this catalog. Its
  26/26 is a pipeline check; it is not a model-quality claim.
* `sdk-s3` is the only run that goes through `openminion.Agent` with skills selected.
  Its low `cite_hit` is the act-loop closure failure described in `docs/FINDINGS.md`
  F5, reproduced with a fixture that cannot satisfy the closure schema — a real model
  may do better, but the failure shape (narrative instead of typed answer) is what
  the run record shows.
* `gemini-k2` and `gemini-k2-run2` are **live-model** runs: one free-tier Gemini model
  (`gemini-3.5-flash-lite`) reached over the OpenAI-compatible endpoint
  `https://generativelanguage.googleapis.com/v1beta/openai` with `--provider openai`,
  every request still passing through the capture proxy. They are two passes of the
  identical command, kept apart on purpose: the failures move between them (Q06 fails
  in both, Q12 in one of two), so a single pass would overstate precision. No run
  used a paid provider; the key is not in the repository.
* In both live runs every refusal item was refused correctly (26/26) and **no**
  citation failed validation (0/56 hallucinated): the failure mode of a live model
  here is picking a real sentence from the right runbook that does not answer the
  question, not inventing one.
