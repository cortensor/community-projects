# long_brief, offline: a five-turn agent job against a replay of Cortensor's public week

**Offline. A stand-in model on this machine, no real provider.** The stand-in answers every turn properly, so every failure here is one the run injected on purpose, at the rate Cortensor's own public Portal statistics show. It says what failed requests do to a multi-turn agent written three ways. It says nothing about answer quality, and it is not a measurement of Cortensor: the live runs are on [their own page](live-portal.md).

**Read with the live result.** This page puts the Portal's public failure share on every request, the turn's answer included. The first live brief showed that on the Portal the failures counted in that share were, for the three quarter hours it ran in, all one request OpenMinion adds itself, while every answer request was answered ([live-portal.md](live-portal.md)). So the tables below show what each way does at a given failure rate. They are not a forecast of how often a script finishes on the live Portal.

## What was run

- One agent job: write a short farm briefing in five OpenMinion agent turns (a typed plan, three sections, a typed check), then save it. Code: [examples/long_brief](../../examples/long_brief).
- Three ways of running it, against the same provider and, request for request, the same failures:
  - **plain script**: five `Agent.run` calls in a row; the first failure ends the brief.
  - **script in a retry loop**: the same script started again from the top after a failure, with Outlast's backoff between tries, for up to 300 turn attempts per brief.
  - **Outlast job**: each turn is a checkpointed step, tried up to 60 times; a failed turn is tried again, finished turns are not.
- Failures: each brief is given the failure share of one hour of [Cortensor's public Portal statistics](../../research/portal-stats-7d-2026-12-17.json) for the week to 2026-12-17 (3,076 requests, 54.0 % failed; 137 hours with traffic), in even steps through the week. A failing request gets HTTP 502.
- OpenMinion 0.1.27, lean settings (automatic fact extraction off), plain-text replies: two model requests per turn (the answer, then OpenMinion's freshness classifier).
- Every request passed through a counting relay on 127.0.0.1. The request numbers below are the relay's.
- Waits between tries ran on a clock 600 times faster than real time. Nothing was timed against a real provider, so no durations are given.

## Result with the Cortensor Portal preset

OpenMinion's `cortensor-portal` preset sends each request once: its retries are switched off for the Portal (`max_retries = 0`, reason code `cortensor_portal_no_idempotency` in OpenMinion's source). Three seeds of 40 briefs, 120 briefs in all.

|  | plain script | script in a retry loop | Outlast job |
| --- | ---: | ---: | ---: |
| briefs run | 120 | 120 | 120 |
| briefs finished | 11 of 120 (9.2 %) | 113 of 120 (94.2 %) | 120 of 120 (100.0 %) |
| turn attempts | 251 | 9320 | 1190 |
| turns that answered | 142 | 4256 | 600 |
| model requests sent | 393 | 13576 | 1790 |
| of them failed (HTTP 502 from the stand-in) | 162 | 7379 | 894 |
| requests per finished brief | 35.7 | 120.1 | 14.9 |

- Unfinished briefs ended by: plain script: ProviderError: 109; retry loop: ProviderError: 7; Outlast job: none.
- The Outlast jobs left 0 dead; the most attempts any one turn needed was 9 of 60 allowed. Checkpoints saved 1152 turns that a restart from the top would have run again.

### By how bad the hour was

| share of the hour's requests that failed | plain script | script in a retry loop | Outlast job |
| --- | ---: | ---: | ---: |
| under 5 % | 9 of 9 | 9 of 9 | 9 of 9 |
| 5 to 50 % | 0 of 18 | 18 of 18 | 18 of 18 |
| 50 to 60 % | 2 of 87 | 81 of 87 | 87 of 87 |
| 60 % and more | 0 of 6 | 5 of 6 | 6 of 6 |

### Per seed

| Seed | Way | Briefs | Finished | Turn attempts | Model requests | Failed requests |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | plain script | 40 | 4 | 88 | 140 | 55 |
| 1 | script in a retry loop | 40 | 39 | 2369 | 3497 | 1824 |
| 1 | Outlast job | 40 | 40 | 390 | 590 | 280 |
| 2 | plain script | 40 | 4 | 81 | 126 | 52 |
| 2 | script in a retry loop | 40 | 38 | 3067 | 4484 | 2411 |
| 2 | Outlast job | 40 | 40 | 400 | 600 | 296 |
| 3 | plain script | 40 | 3 | 82 | 127 | 55 |
| 3 | script in a retry loop | 40 | 36 | 3884 | 5595 | 3144 |
| 3 | Outlast job | 40 | 40 | 400 | 600 | 318 |

## Result with the generic preset

The same run behind OpenMinion's `custom-openai-compatible` preset, which sends a failed request again inside the turn (up to nine sends). One seed of 40 briefs.

|  | plain script | script in a retry loop | Outlast job |
| --- | ---: | ---: | ---: |
| briefs run | 40 | 40 | 40 |
| briefs finished | 40 of 40 (100.0 %) | 40 of 40 (100.0 %) | 40 of 40 (100.0 %) |
| turn attempts | 200 | 200 | 200 |
| turns that answered | 200 | 200 | 200 |
| model requests sent | 732 | 732 | 732 |
| of them failed (HTTP 502 from the stand-in) | 351 | 351 | 351 |
| requests per finished brief | 18.3 | 18.3 | 18.3 |

With the SDK's own retries on, every way finished every brief, and the cost of the failures moved into the request count. The three ways show the same numbers because they met the same failures and no turn failed.

## Control: no failures

Portal preset, no request made to fail, 5 briefs.

|  | plain script | script in a retry loop | Outlast job |
| --- | ---: | ---: | ---: |
| briefs run | 5 | 5 | 5 |
| briefs finished | 5 of 5 (100.0 %) | 5 of 5 (100.0 %) | 5 of 5 (100.0 %) |
| turn attempts | 25 | 25 | 25 |
| turns that answered | 25 | 25 | 25 |
| model requests sent | 50 | 50 | 50 |
| of them failed (HTTP 502 from the stand-in) | 0 | 0 | 0 |
| requests per finished brief | 10.0 | 10.0 | 10.0 |

## What this shows, and what it does not

- Behind the Portal preset, at the Portal's own published failure rates, the plain five-turn script finished 11 of 120 briefs (9.2 %). Arithmetic for the 40 hours these briefs were given predicts 10.1 %, and 12.7 % over all 137 hours of the week (a turn's answer request decides it, and it is sent once, so a brief finishes with the fifth power of the hour's success share).
- The retry loop finished 113 of 120 and the Outlast job 120 of 120. The loop sent 13576 requests and the job 1790: the job did the same work with 87 % fewer requests, because it repeats one turn, not the brief.
- The difference between the two presets is the SDK's retry policy, not the provider: with retries on, a plain script survives the same failures. The Portal preset has them off for a stated reason (no idempotency), so on the Portal the retrying has to happen above the SDK, and a retry above the SDK repeats a whole turn. That is what a checkpointed step is for.
- Not shown: anything about a real provider. Real failures cluster, a real request takes seconds to minutes, and a real model's reply can fail validation. The stand-in fails each request independently and always answers well. The first live brief met all three: [live-portal.md](live-portal.md).
- Not compared: a script that retries each turn where it failed and keeps the answers in memory. It would send about as many requests as the job. What it does not have is the answers after its process stops; that case is the kill in [the Farmhand demo](../../examples/farmhand) and in [the chaos benchmark](chaos-offline.md), not this page.
- Not shown: time. A retry costs waiting as well as requests, and nothing here measures it.

## Requests per turn, pinned by tests

| Turn | OpenMinion's defaults | Lean settings |
| --- | ---: | ---: |
| answer in plain text | 3 (fact extraction, answer, freshness classifier) | 2 |
| answer through OpenMinion's `respond` call | 2 | 1 |
| answer after one call to a READ_ONLY tool | 8 | not measured |

Tests: `test_requests_per_turn_default_against_lean`, `test_requests_on_the_wire_when_every_request_is_refused` (nine sends under the generic and Groq presets, one under the Portal's) in [tests/examples/test_profiles.py](../../tests/examples/test_profiles.py), and `test_a_turn_that_calls_one_read_only_tool_costs_eight_model_requests` in [tests/integration/test_stub_tools.py](../../tests/integration/test_stub_tools.py).

## Run it again

```bash
uv run python -m examples.long_brief --provider stub-portal --fail replay --runs 40 --seed 1   # and --seed 2, 3
uv run python -m examples.long_brief --provider stub --fail replay --runs 40 --seed 1
uv run python -m examples.long_brief --provider stub-portal --runs 5
```

The same seed gives the same failures. The reports of these runs are kept beside this page in [long-brief-offline/](long-brief-offline/).
