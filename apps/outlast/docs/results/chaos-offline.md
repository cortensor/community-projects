# Outlast chaos benchmark: simulation, offline stub provider

Run `20261218T135056Z`, 2026-12-18 15:13:17 UTC. 1000 jobs per seed, seeds 1, 2, 3, 3 model calls per job, provider `replay`, clock ×300, 137 simulated hours of jobs and faults then up to 24 to settle.

**This is a simulation.** It ran on one machine with no real model and no real network. It shows what happens to work when processes die, laptops close and links drop. It says nothing about answer quality.

Outlast: 0 lost, 0 duplicated, 0 wrong. The same 3000 business keys were run with the live view off and with it on (6 runs).

## Result, all seeds together

| Arm | Business keys | Completed | Duplicated | Wrong | Lost | Failed | Stuck | Unacknowledged | Model requests | Requests per completed key | Median s to record | 95th percentile | Longest |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Stock A2A jobs, same-key retry (`baseline1`) | 3000 | 1665 | 0 | 92 | 0 | 1212 | 0 | 31 | 13182 | 7.92 | 311 | 1427 | 3952 |
| Stock A2A jobs, fresh-key retry with its own duplicate guard (`baseline2`) | 3000 | 3000 | 0 | 0 | 0 | 0 | 0 | 0 | 24426 | 8.14 | 654 | 3286 | 9543 |
| Outlast, live view off (`outlast`) | 3000 | 3000 | 0 | 0 | 0 | 0 | 0 | 0 | 19564 | 6.52 | 542 | 2041 | 6869 |
| Outlast, live view on (`outlast_view`) | 3000 | 3000 | 0 | 0 | 0 | 0 | 0 | 0 | 19582 | 6.53 | 526 | 2063 | 5287 |

One business key is one piece of work that should be recorded once. Each ends in exactly one column:

- **completed**: one ledger row, and the sender of that input was told it is done
- **duplicated**: more than one ledger row for one business key
- **wrong**: a row holding input nobody sent, or a sender told "done" for input that is not what was recorded
- **lost**: no ledger row, yet a sender was told it is done
- **failed**: no ledger row, and every sender was told so (gave up, dead, or conflict)
- **stuck**: no ledger row, and a sender was still trying when the run ended
- **unacknowledged**: one ledger row, but the sender of that input was never told it is done

Time to record is simulated seconds from the moment a job was due to be submitted to the moment its ledger row was written, over completed keys only. Model requests count every request the stand-in provider received, failed ones included.

## Reading it

- `baseline1` completed 1665 of 3000 business keys (55.5%). The rest: 92 wrong, 1212 failed, 31 unacknowledged.
- `baseline2` recorded every one of its 3000 business keys exactly once, as Outlast did. It gets there by hand: a crash-safe to-do list on the sender, a new sender-scoped key for every try, a deadline, and a duplicate check inside its ledger transaction. Against it, Outlast made 20% fewer model requests (19564 against 24426) and its 95th-percentile time to record was 38% shorter (2041 s against 3286 s).

## Per seed

| Seed | Arm | Keys | Completed | Duplicated | Wrong | Lost | Failed | Stuck | Unacknowledged | Model requests | Median s to record | 95th percentile | Settled | Worker kills | Sender kills | Freezes | Link cuts | Bystander runs | Wall s |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|
| 1 | `baseline1` | 1000 | 559 | 0 | 31 | 0 | 394 | 0 | 16 | 4408 | 310 | 1489 | after 6.6 s | 34 | 34 | 34 | 68 | 68 | 1646.3 |
| 1 | `baseline2` | 1000 | 1000 | 0 | 0 | 0 | 0 | 0 | 0 | 8081 | 652 | 3467 | after 5.7 s | 34 | 34 | 34 | 68 | 68 | 1646.4 |
| 1 | `outlast` | 1000 | 1000 | 0 | 0 | 0 | 0 | 0 | 0 | 6382 | 528 | 1964 | after 7.8 s | 34 | 34 | 34 | 68 | 68 | 1646.3 |
| 1 | `outlast_view` | 1000 | 1000 | 0 | 0 | 0 | 0 | 0 | 0 | 6387 | 515 | 1955 | after 7.7 s | 34 | 34 | 34 | 68 | 68 | 1646.6 |
| 2 | `baseline1` | 1000 | 553 | 0 | 31 | 0 | 408 | 0 | 8 | 4370 | 315 | 1379 | after 6.6 s | 34 | 34 | 34 | 68 | 68 | 1646.2 |
| 2 | `baseline2` | 1000 | 1000 | 0 | 0 | 0 | 0 | 0 | 0 | 8246 | 672 | 3357 | after 6.2 s | 34 | 34 | 34 | 68 | 68 | 1646.2 |
| 2 | `outlast` | 1000 | 1000 | 0 | 0 | 0 | 0 | 0 | 0 | 6582 | 576 | 2102 | after 6.7 s | 34 | 34 | 34 | 68 | 68 | 1646.6 |
| 2 | `outlast_view` | 1000 | 1000 | 0 | 0 | 0 | 0 | 0 | 0 | 6590 | 539 | 2154 | after 5.6 s | 34 | 34 | 34 | 68 | 68 | 1646.5 |
| 3 | `baseline1` | 1000 | 553 | 0 | 30 | 0 | 410 | 0 | 7 | 4404 | 309 | 1427 | after 11.2 s | 34 | 34 | 34 | 68 | 68 | 1646.2 |
| 3 | `baseline2` | 1000 | 1000 | 0 | 0 | 0 | 0 | 0 | 0 | 8099 | 638 | 3081 | after 11.6 s | 34 | 34 | 34 | 68 | 68 | 1646.1 |
| 3 | `outlast` | 1000 | 1000 | 0 | 0 | 0 | 0 | 0 | 0 | 6600 | 517 | 2013 | after 7.8 s | 34 | 34 | 34 | 68 | 68 | 1646.5 |
| 3 | `outlast_view` | 1000 | 1000 | 0 | 0 | 0 | 0 | 0 | 0 | 6605 | 513 | 2052 | after 7.8 s | 34 | 34 | 34 | 68 | 68 | 1646.8 |

Schedules (the same digest means the same jobs and faults at the same times):

- seed 1: `b552f6d9c167f6c07f63ab47d2498d2d15fbbc98fdf6c93315f8cb2ef03824eb` (1000 normal, 50 duplicate, 50 conflicting submissions)
- seed 2: `a1153c83be4920d9224741f8820771a6e9db1019caa3910dae8fa51a53ac10b8` (1000 normal, 50 duplicate, 50 conflicting submissions)
- seed 3: `6a14b6f6623c1d1d301c79d90f9c784a55ac5e167abd4941c21ffd7c3e760492` (1000 normal, 50 conflicting, 50 duplicate submissions)

## Settings

- `clock_speed`: 300.0
- `model_calls_per_job`: 3
- `a2a_stale_heartbeat_real_seconds`: 1
- `a2a_stale_heartbeat_clock_seconds`: 300.0
- `outlast_worker_pool`: 8
- `model_call_timeout_clock_seconds`: 600.0
- `a2a_request_timeout_real_seconds`: 0.3
- `baseline_job_deadline_clock_seconds`: 7200.0
- `openminion`: 0.1.27
- `python`: 3.12.16
- `inner_attempts_per_model_call`: 3
- `inner_attempts_source`: openminion.modules.llm.config.RetryConfig().max_retries + 1
- `a2a_job_threads`: 8
- `baseline1_retries`: 5
- `baseline2_retries`: unlimited
- `poll_backoff`: 5 s doubling to 300 s, full jitter (same as Outlast's sender)

## Assumptions

1. Everything ran on one machine against a local stand-in for the model provider. No real model and no real network were involved, so this measures the plumbing around the model, not the model.
2. The workload is one kind of job: a fixed number of model calls, then one row written to a ledger. In the Outlast arms the ledger is a table in the same SQLite file as the job store, which is the mode Outlast promises exactly-once for. Effects on outside systems (a message, an HTTP call) are at-least-once in Outlast and are not measured here. There are no cancels, no approvals, no workflow changes and no invalid input, so the zeros below speak for this workload and these faults, not for those paths.
3. The clock is sped up, the same for every process. Waits, backoffs, latencies and fault durations are in simulated seconds. What the machine really does is not sped up: starting a process, a request over loopback and a write to disk take the real time they take, and each real second counts as `clock_speed` simulated seconds. A process that needs one real second to start is away for minutes of simulated time, in every arm. So the times below are longer than they would be at real speed and are for comparing the arms with each other, not for predicting real durations.
4. OpenMinion's A2A layer keeps real time and takes its stale-heartbeat limit in whole seconds, never less than one. The stock arms are given 1 real second. At the default clock speed of 300 that is 300 simulated seconds, the limit OpenMinion ships with; at another speed it is that many simulated seconds instead (see `a2a_stale_heartbeat_clock_seconds` in the settings). The limit decides two things for a stock arm: how long a job may run before a second process on the same A2A store fails it, and how long it takes to learn that a job died with its worker.
5. In `replay` mode the stand-in provider replays, hour by hour, the failure rate and latency of Cortensor Portal's public statistics for the 7 days to 2026-12-17 (137 hours that had traffic; latency drawn from a lognormal through each hour's p50 and p95, capped at 900 s). When a run goes on past the last hour, in the settle phase, the week starts again from its first hour. The file does not say how long a failed request took, so a failure takes as long as a success. In `fixed:<rate>` mode every request fails with that probability.
6. A model call is abandoned after the call timeout in the settings, in every arm. The stand-in's latency reaches 900 s, so with the default of 600 s the slowest requests count as failures for everyone. An A2A request is likewise abandoned after the request timeout in the settings.
7. Every arm of a seed meets the same schedule (same jobs, same faults, same times; see the digest). Kills and freezes land at real moments, so the stock arms' counts move a little from run to run. Outlast's zeros must not.
8. Faults: the worker is killed, the sender is killed, the worker is frozen (a closed laptop), the link is cut (dropped, stalled, or replies lost), and OpenMinion's own read-only `a2actl agents list` is run against the worker's A2A store. After the fault phase comes a settle phase with no faults; whatever is unfinished at its end is `stuck`.
9. A duplicate is the same sender submitting the same key and input again, one extra submission, from a second outbox that has no record of the first (it lives in the same sender process and dies with it). A conflict is another sender reusing the key with other input, also one extra submission. The same key and input from a different sender is not in the benchmark. Outlast would answer that CONFLICT, because a key belongs to its sender; this is the one case where its stricter rule costs something, since that second sender is told of a conflict although its input is what was recorded.
10. The stock-A2A arms are our reading of how one would use A2A jobs; its docs give no retry rule. Where a choice had to be made they got the benefit of it: a crash-safe to-do list on the sender, an unreachable worker never counted as a failed try, the same poll backoff as Outlast, and model calls retried inside a job as often as OpenMinion retries them by default. One choice cuts both ways: a job still unfinished at the deadline in the settings is tried again, which rescues `baseline2` from jobs that will never finish, but in `baseline1` each such expiry uses up one of its five retries.

## Run it again

```
uv run python -m outlast.chaos --jobs 1000 --seeds 1,2,3 --steps 3 --provider replay --clock-speed 300 --hours 137 --settle-hours 24
```

## Where this run came from

- Code: commit `d528d8f` of this repository (branch `build/outlast-core`), the state after the final code review's fixes.
- Command: `make chaos`. It took 82 minutes on one Apple-silicon laptop (macOS 26.2), four runs at a time.
- The numbers above are this run's `report.json`, kept beside this page as [chaos-offline.json](chaos-offline.json).
- An earlier run at clock x600 is not published. At that speed OpenMinion's stale-job limit of one real second stood for 600 simulated seconds, twice what OpenMinion ships with, which made the stock arms look slower to notice a dead job than they are. x300 makes it the shipped 300 seconds.

## What we claim from it, and what we do not

- Used the plain way (start a job, retry under the same key), stock A2A jobs finished 55.5 % of the work under these faults. Outlast finished all of it, with nothing lost, duplicated or wrong.
- A careful hand-built layer on stock A2A jobs (`baseline2`) also finished all of it. Against that, Outlast's measured advantage is 20 % fewer model requests and a 38 % shorter 95th-percentile time to record. It is not a correctness advantage.
- Nothing here is a measurement of Cortensor itself. The provider is a stand-in that replays Cortensor's public Portal statistics. A live run later showed that those statistics are not the rate at which answers are lost ([live-portal.md](live-portal.md)), so read this as behaviour at that failure rate, not as a forecast of the Portal.
