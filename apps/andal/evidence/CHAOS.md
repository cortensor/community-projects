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

## Silence instead of errors: `--chaos-slow`

`python scripts/chaos_sim.py --slow`: 200 calls per row through the real gateway code and real threads, two Portal aliases (oss-20b, with qwen as its fallback), a mock upstream that always answers 200. A share of upstream attempts is held back before it goes out. Time is scaled 1:400: the 0.4 s delay stands for Portal's measured ~160 s cold start, the 0.3 s deadline for a 120 s per-call agent timeout, the 0.05 s hedge for 20 s. Seed 7. A simulation of the delay mix, not a measurement of Portal.

| delayed attempts | raw: answered before the deadline (of 200) | with Andal (hedging) | p95 latency, raw → Andal (scaled s) |
|---|---|---|---|
| 10% | 175 [82%–91%] | 195 [94%–99%] | 0.41 → 0.06 |
| 30% | 129 [58%–71%] | 175 [82%–91%] | 0.41 → 0.41 |
| 50% | 90 [38%–52%] | 145 [66%–78%] | 0.41 → 0.41 |

Hedging answers late calls from the fallback, so a call misses the deadline only when both attempts are held back (about rate², e.g. 9% at 30%). The p95 stays at the delay from 30% on because that is where both attempts are slow in more than 5% of calls. Hedging adds load: every hedged call is two upstream requests, which is why Andal suppresses hedges while the router reports saturation (`hedge_suppress_capacity_share`).

## GameDay: rehearse a bad night in five minutes

Borrowed from chaos engineering practice (Netflix, AWS GameDays): break the dependency on purpose, while you are watching, before it breaks on its own.

1. `andal gateway --chaos 0.3 --chaos-slow 0.3 --chaos-slow-seconds 160 --chaos-seed 1` (recorded Portal faults plus cold starts; the seed makes the night repeatable).
2. Point your agent at `http://127.0.0.1:8787/v1` (`andal setup` writes the OpenMinion config) and run your usual task, or `andal bench --models <alias> --runs 1`.
3. Read what happened: `andal top` for a live per-model view while it runs, `andal card runs/ledger.jsonl` for success with intervals, failure kinds and error-budget burn.
4. Compare with `raw/<alias>`, which goes through the same chaos without repairs. The gap is what Andal buys your agent; what still fails is what your agent must handle itself (turn timeouts, retries at the task level).
