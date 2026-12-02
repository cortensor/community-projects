# FlakeScope report: order_agent.py

**Verdict: flaky** — order_agent.py passed 7 of 8 probe runs, but every run logged untracked closure calls and 1 run returned a freshness refusal instead of an answer.

- Runs: 8, median 17.2 s
- User-visible failures: 1/8 (runs [1])
- Runs with internal symptoms: 8/8

## Symptoms

| Symptom | Runs | Known issue |
|---|---|---|
| `closure_call_untracked` | 8/8 [1, 2, 3, 4, 5, 6, 7, 8] | [926](https://github.com/openminion/openminion/issues/926) |
| `freshness_refusal` | 1/8 [1] | — |

## Reviewer findings

### `closure_call_untracked` (runs [1, 2, 3, 4, 5, 6, 7, 8])

The closure judge's LLM call is never registered with the call-order tracker, so each closure logs context.manifest.validation_failed with the full manifest dumped in. It fires in all 8 runs but is telemetry noise and does not change what the user sees.

Next step: Track as known issue #926; downgrade the manifest log to debug or register the closure call with the tracker so logs stop flooding.

### `freshness_refusal` (runs [1])

On a local-tool order lookup, the freshness classifier decided the request needed exact-date live evidence, found none, and replaced the answer with a refusal apologizing and asking to retry with live data. The reply returned no order information at all. This is one of eight runs and is not reported upstream yet.

Next step: Reproduce with a local-tool order lookup, then widen the freshness classifier's exemption for local data sources so an empty exact-date stamp does not convert a valid lookup into a refusal.

## Next steps

- Fix the freshness refusal in run 1 first: add a regression probe case for local-tool order lookups and exempt them from exact-date freshness gating.
- File the freshness_refusal symptom upstream since no known issue covers it.
- Address issue #926 for closure_call_untracked to cut manifest log noise across all runs.
- Re-run the probe at 8+ runs after the freshness fix to confirm the user-visible failure rate drops to zero.

## Runs

| Run | Exit | Seconds | Symptoms | Reply |
|---|---|---|---|---|
| 1 | 0 | 17.6 | closure_call_untracked, freshness_refusal | openminion: I couldn't provide a grounded current shopping answer because Missing exact-da |
| 2 | 0 | 19.0 | closure_call_untracked | openminion: **Order A-104 — Status: Ready**  A live lookup against the order system return |
| 3 | 0 | 17.4 | closure_call_untracked | openminion: Order A-104 is **ready**. |
| 4 | 0 | 17.2 | closure_call_untracked | openminion: Order A-104 status: **ready**  The live order lookup returned "ready," meaning |
| 5 | 0 | 15.8 | closure_call_untracked | openminion: Order A-104 is currently marked **ready** — it has been prepared and is awaiti |
| 6 | 0 | 15.4 | closure_call_untracked | openminion: Order A-104 is **ready** — it's cleared and waiting to be picked up or process |
| 7 | 0 | 15.7 | closure_call_untracked | openminion: Order A-104 is currently **ready** — cleared for the next stage (pickup or dis |
| 8 | 0 | 16.4 | closure_call_untracked | openminion: Order A-104 status: **ready** — cleared for the next stage (pickup or dispatch |
