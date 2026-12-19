# Chaos run (offline)

`python scripts/chaos_sim.py`: 400 calls per cell through the real gateway code, with a mock upstream that always answers 200; `--chaos` replaces that share of upstream attempts with a fault Portal really produced (router_capacity 503, tool-contract 502, timeout). Seed 7. Brackets are 95% Wilson intervals. This is a simulation of the fault mix, not a measurement of Portal.

| injected fault rate | raw: calls delivered (of 400) | with Andal |
|---|---|---|
| 10% | 360 [87%–93%] | 399 [99%–100%] |
| 30% | 282 [66%–75%] | 387 [94%–98%] |
| 50% | 184 [41%–51%] | 330 [78%–86%] |
| 70% | 104 [22%–30%] | 248 [57%–67%] |

With 2 retries and independent faults, the ceiling at 50% would be 87.5%. Andal stays below it on purpose: the circuit breaker cools a model after 2 consecutive failures and the retry budget caps retries at one per request per minute, so a provider having a bad night is not hit with a retry storm. Raise `max_retries` or `retry_budget` for a more patient profile.

Try your own agent against it: `andal gateway --chaos 0.3`. Add `--chaos-slow 0.3 --chaos-slow-seconds 160` to also delay attempts by Portal's measured cold start, which tests hedging and timeouts rather than retries (`test_chaos_slow_delays_the_primary_and_the_hedge_answers_first`).
