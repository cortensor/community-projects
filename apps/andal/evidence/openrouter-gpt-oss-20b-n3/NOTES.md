# OpenRouter gpt-oss-20b, N=3: a partial run that ran into the provider's billing limit

**Status: partial, stopped by hand.** The plan was 7 tasks x 3 runs x 2 arms (42 turns). 41 turns finished: 20 raw, 21 andal. The ledger holds 352 upstream calls; 211 of them got HTTP 402 from OpenRouter, the first at 23:24:20 local time. The run was stopped there, because the account is on the free tier (total usage $0.16) and adding credit is the owner's decision. Full traces (11 MB) are not committed. The ledger and the per-turn bench rows are.

## Headline, read with care

| | raw | andal |
|---|---|---|
| tasks passed | 10/20 (50%) [30%–70%] | 14/21 (67%) [45%–83%] |
| pass^1 / pass^2 / pass^3 | 0.50 / 0.19 / 0.17 | 0.67 / 0.43 / 0.29 |

The intervals overlap, so this run alone does not show a difference. The pass^k gap is in the expected direction, but it rests on 3 runs per task under a billing fault.

## Where every failure came from

Each failed turn was matched to the ledger calls inside its time window (`t0`–`t1`, same arm):

| | raw | andal |
|---|---|---|
| turns with no 402 inside | 4, all passed | 3, all passed |
| turns with at least one 402 inside | 16: 6 passed, 10 failed | 18: 11 passed, 7 failed |
| failed turns with no 402 inside | **0** | **0** |

**No failure in either arm came from the model's output format or from a repair.** Every failure was an upstream 402 that reached OpenMinion. Under the same fault, the andal arm finished 11 of 18 turns and the raw arm 6 of 16. This comes from retries of the other kinds of error inside those turns, not from handling the 402 itself: at this commit the gateway did not retry a 402: none of the 111 andal-arm 402 calls was retried.

## Two findings about how OpenMinion surfaces a provider error

The 402s show what an agent's user actually sees when a provider fails part-way through a turn:

1. **A billing error turns into a domain refusal.** In the `structured` task (invoice extraction), the first 3–5 calls of the turn got 402. The turn then ended with *"I couldn't provide a grounded current finance answer because Missing exact-date evidence for an exact-date freshness answer"* (3 of the 4 `structured` failures). Nothing in the task asks for current data. A provider error in an early classifier step comes out as a confident, answer-shaped refusal, and the word "provider" never appears.
2. **A billing error turns into "closure judgment unavailable".** In the `tool_single` failures, the tool ran with the right argument (`lookup_order(A-104)`), the closure-judge call got 402, and the turn was marked unverified. This is the same surface as the Portal capacity errors in WHAT_WE_LEARNED.

Both are fail-closed, which is correct. But a user cannot tell "your provider is out of credit" from "your question needs live data". Andal's ledger can: every call carries its status.

## What changed in Andal because of this run

OpenRouter's 402 body says *"Retry after in-flight requests settle, or add credits"*, and the ledger shows 200s arriving between the 402s in the same turn. That 402 is transient, so the gateway now retries it as `payment_402_inflight`. Retries still count against the retry budget, and failover applies when a fallback is configured. A plain out-of-credit 402 stays final. Test: `tests/test_gateway.py::test_inflight_402_is_retried_but_out_of_credit_402_is_final`.

This was not re-run live: there is no credit to spend.

## Correction (2026-12-19): the raw `subagent` row is not raw

Before commit `bf8c155`, the bench's `subagent` task started its child agent without a model, so the child ran on the andal arm even in the raw column (WHAT_WE_LEARNED.md, finding 31). In this run the raw arm passed `subagent` 3/3. Those passes may have been helped by Andal, so the raw total here may be too high by up to 3 tasks. The andal column and every per-call number (ledger, delivered calls, repairs) are unaffected. The fixed bench was checked with a raw-only run: all child calls went to `raw/<model>`.
