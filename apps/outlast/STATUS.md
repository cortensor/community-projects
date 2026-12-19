# Project status: Outlast

**Maintainer:** @martinvibes
**Current version:** v0.1.0 (2026-12-18)
**Status:** Active. Built and tested offline. First live runs made on 2026-12-18 and 19, small ones.

## Current state

| Part | State | Evidence |
| --- | --- | --- |
| Outlast library: job store, workflows with checkpointed steps, worker, retry budgets and backoff, exactly-once effects, approvals that survive restarts | Built, tested | `make test`, [tests/unit](tests/unit), [tests/integration](tests/integration) |
| Two services over OpenMinion A2A: endpoint, outbox, deliverer, cancel, live view | Built, tested with real processes, kills and cut links | [tests/integration/test_crash.py](tests/integration/test_crash.py), [tests/integration/test_resilience.py](tests/integration/test_resilience.py) |
| Offline benchmark: 3,000 jobs, three seeds, four arms | Run once, published | [docs/results/chaos-offline.md](docs/results/chaos-offline.md) |
| `long_brief`: a five-turn agent measured three ways | Run offline on three seeds, published | [docs/results/long-brief-offline.md](docs/results/long-brief-offline.md) |
| Farmhand: office workflow, ledger, demo with a kill | Built, tested; the demo runs in CI | `make demo`, [tests/examples](tests/examples) |
| Findings about OpenMinion 0.1.27 | Eight reports and two notes of evidence for existing issues drafted, each with a reproduction and a canary | [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md), [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md), [UPSTREAM.md](UPSTREAM.md) |
| Live runs: Groq | Tried. Groq's free plan refused all 57 requests as too large; the measurement cannot run there | [docs/results/live-groq.md](docs/results/live-groq.md) |
| Live runs: Cortensor Portal | A pilot of one brief on `oss-20b`, which found two faults in how our code read a reply, and a first farm message, which found one in our prompt; all fixed. Runs on the corrected code were started during a disruption the Portal reported itself. The job finished its first brief at 06:36:30 UTC on 2026-12-19, 5 of 5 turns in 24 tries, through the Portal's outage, a restart of its worker and a sleep of our own laptop; the plain script had ended at its first turn with nothing kept. The other five briefs, `gemma4` and 29 of the 30 farm messages are not finished; one farm message had been read, exactly | [docs/results/live-portal.md](docs/results/live-portal.md), [docs/runbooks/live.md](docs/runbooks/live.md) |

Tests: more than 600, all offline. The fast set and the demo run on Linux in CI for every push; the slow set (real processes, SIGKILL, two services) runs with `make test-all`.

## Next steps

1. Larger live runs, on a Portal plan with a larger allowance and on a Groq plan that accepts a 45,000-byte request, so that the network's part can be told from the model's.
2. File the upstream reports, U8 first.
3. A chat front end for Farmhand (Telegram), and the two services on two machines.
4. An owner assistant that answers questions from the ledger with read-only tools, once a tool-using turn costs fewer requests.

## Known issues and limits

- **Few live numbers.** The two large tables come from a stand-in model that always answers well and fails each request independently. Real failures cluster and real replies can be wrong: the first live brief showed both, and showed two faults of ours that no offline test had found ([docs/results/live-portal.md](docs/results/live-portal.md)). The live runs are small, on one model and one network, with no second provider to compare.
- **Reading a live model's reply is the newest code here.** It was written from seven real replies of `oss-20b`, which are its test fixtures. Another model will reply in other ways.
- **One worker process per job store.** A second worker on the same store refuses to start. Steps of different jobs run on a thread pool inside it.
- **A model turn can repeat once** if the process dies after the model answered and before the step was saved. Effects (`ctx.effect`) cannot: they commit with their receipt.
- **OpenMinion is pinned to 0.1.27.** The A2A Python module is not on OpenMinion's list of supported imports, so every use of it by the library is in one file, [outlast/a2a_adapter.py](outlast/a2a_adapter.py) (the benchmark's stock arms in [outlast/chaos/baseline.py](outlast/chaos/baseline.py) use it directly, to be measured against). Outlast uses no private name of OpenMinion: a test reads the library and the examples for them ([tests/unit/test_import_isolation.py](tests/unit/test_import_isolation.py)).
- **Two processes that share one OpenMinion home** are kept from building runtimes at the same moment by a file lock only when both use Outlast. Give each service its own home, as the examples do.
- **Two rare failures inside an agent's first turn in a new home** remain when agents start together: `UNIQUE constraint failed: migrations.version` and `database is locked` (8 of 1,600 runs in our trials of the upstream fix). They are OpenMinion's, they happen outside Outlast's start lock, and Outlast's worker tries the turn again.
- **Secrets in error text.** Outlast removes the values of environment variables named like secrets (KEY, TOKEN, SECRET, PASSWORD) from every error text it stores. It cannot do that for OpenMinion's own state files: if a provider repeats the key in an error, OpenMinion keeps it in the home. A secret that is not in the environment of the Outlast process is not recognised. The process log is not cleaned: the traceback of an internal error of the worker goes to it as it is.
- **An authentication error is tried again like any provider error**, because from here a wrong key cannot be told from a gateway that answers 401 under load. A wrong key therefore uses the step's whole budget before the job rests as dead. `--preflight` catches a wrong key before a run.
- **The OpenMinion home grows** by about 380 KB per agent turn (snapshots and telemetry). Outlast does not delete OpenMinion's files; the runbook has a cleanup command.
- **POSIX only.** File locks use `fcntl`; tested on macOS and Linux.
- **Farmhand reads with a stand-in in the demo.** The stand-in answers from the fixtures. How the Portal's `oss-20b` read the 30 fixture messages is on the live page, as far as that run got: at 06:16 UTC on 2026-12-19, one message, read exactly.
- **No single command runs Farmhand against a real model.** The office service starts with `--provider`, and the accuracy command reads the 30 fixtures with a real model; a sender and an owner for the live office are the demo's code, not a command.
- **A sale with no word on payment is recorded as paid** when the model reads it so; the fixtures always say.
- **The demo shortens waits.** A failed turn is tried again after 0.3 to 2 seconds instead of 5 seconds to 5 minutes, and a job waiting for the owner is asked about every half second instead of every 10 minutes.
- Decisions made while building, each with what it costs if wrong, and the smaller points left open: [docs/decisions/m0-m3.md](docs/decisions/m0-m3.md) and [docs/decisions/m4.md](docs/decisions/m4.md).
