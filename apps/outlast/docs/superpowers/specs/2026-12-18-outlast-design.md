# Outlast: design

Date: 2026-12-18. Status: approved by the owner on 2026-12-18; revised the same day after an independent review (changes listed in section 17). Entry for Cortensor Hackathon #5 (DoraHacks 2418).

Items marked **(my call)** were decided by the designer, not the project owner, and can be overruled.

## 1. Intent

Cortensor's inference network is slow and often fails. Its own public feed for 10–17 Dec 2026 reports 3,076 requests, 1,661 failed (54%), with the slowest 5% taking over 7 minutes. In the same week, every one of the 137 hours that had traffic also had at least one success. Work gets through if the agent can wait and try again.

OpenMinion agents cannot do that today. Verified on `openminion==0.1.27` and on the `dev` branch (commit `fb0095b2`):

| # | What happens with OpenMinion's agent-to-agent (A2A) background jobs | Evidence |
|---|---|---|
| B1 | A job that fails once stays failed for its key. Retrying returns the same failed job and never runs the work again. | `research/a2a-job-repro/run.py` case 3 |
| B2 | After the worker process is killed, the unfinished job is never resumed. It is marked failed once it is older than 300 s. | case 4 |
| B3 | Jobs still waiting for a free worker when the process dies are lost. 4 of 12 never started. | case 5 |
| B4 | Starting a job with a key already used, but with different data or from a different sender, returns the old job as if it were the new one. Direct calls reject this; jobs do not. | cases 1 and 2 |
| B5 | A healthy job running longer than 300 s is marked failed, and its finished result thrown away, when any second process opens the same store. `a2actl agents list` is enough. | `cli_kills_job.py` |
| B6 | One plain-answer `Agent.run` makes 1 to 4 model requests, and the model's own replies decide which: an automatic fact-extraction request for messages of 8 characters or more, a freshness classifier request when the answer does not use the `respond` call, and a repair request when the classifier's reply fails its schema. (Corrected 2026-12-18: the first count of a flat 4 came from a stub that answered everything with plain text, the worst case.) | canary `test_requests_per_turn_depend_on_how_the_model_replies`; upstream #777 |

The maintainers fixed B1/B4-style problems for direct calls in PRs #662 and #670 and scoped those PRs to direct calls only. No issue reports them for jobs. Their own guide (`docs/building-agentic-applications.md`) says a stopped turn is not resurrected and that the application must own its workflow state.

**Outlast is that missing layer, built once and reusable:** a small Python library that makes OpenMinion agent work finish on an unreliable network, across two machines, without losing work or recording it twice. It ships with proof (a failure-injection benchmark against stock OpenMinion), a real application (a poultry-farm ledger over Telegram), and fixes offered upstream.

The pitch to judges: "On Cortensor, about half of requests fail, but every hour has successes. Agents that can wait win. OpenMinion's cannot, so we built the part that lets them, measured it, and sent the fixes upstream."

## 2. Goals, non-goals, anti-goals

**Goals**

1. Every submitted job reaches one final state (done, rejected, cancelled) or rests in "dead, needs attention" with its full history, from which an operator can requeue it. It is never silently lost. Its effect on the job store's own database (the ledger) is applied exactly once. Messages to people are sent at least once, with the duplicate window stated and measured. This holds through model failures and timeouts, a killed worker, a killed sender, a dropped network, a sleeping or offline laptop, duplicate submissions, and a cloud redeploy.
2. Runs on stock `openminion==0.1.27`. No fork, no monkeypatching.
3. A reproducible benchmark that shows the difference between stock OpenMinion and Outlast as numbers.
4. A real, useful agent application built on it, run live on Cortensor Portal.
5. Original bug reports and at least one fix pull request to `openminion/openminion`.
6. A complete submission: every item on the organiser's checklist, with no claim that a test or logged run does not back.

**Non-goals**

- A general workflow engine. No branching graphs, no multiple workers sharing one store, no cross-store transactions.
- Interoperating with Google's A2A protocol. OpenMinion's transport does not.
- A web front end. A read-only status page is a stretch item only.
- Multi-tenant security. One bearer token defines one trust domain, as in OpenMinion.

**Anti-goals** (the entry fails if any of these is true, even if it runs)

- A number reaches the ledger that code has not traced to the staff member's own message, unless the owner saw that exact number and approved it.
- The demo only works against the stand-in model.
- The A2A port is reachable from the internet without TLS in front of it and the bearer token.
- The docs claim something no test or logged run shows. Mocked and live results must be labelled.
- Outlast depends on private attributes of OpenMinion (names starting with `_`).

## 3. Approaches considered

| Approach | What it is | Why chosen or not |
|---|---|---|
| **A. Layer above A2A (chosen)** | Outlast keeps its own durable record on both machines and uses OpenMinion's A2A transport between them. | Works on the stock SDK that judges install. Exercises the one building block no other entry uses. Every workaround doubles as a finding. |
| B. Patch OpenMinion's A2A runtime | Fork the module and make its jobs durable in place. | Judges would be testing a fork, not the SDK. The right home for these changes is upstream, so they go there as pull requests (section 11). |
| C. Bypass A2A | Our own HTTP queue, or Redis or Temporal, between the machines. | Reliable and well trodden, but it tests nothing of OpenMinion's and throws away the findings score. |
| D. OpenMinion's project-worker layer | Use its checkpoint and resume features. | Alpha, driven through the CLI, single machine, and not part of the Python SDK surface. |
| E. Worker pulls from the sender | The laptop dials out and fetches work, so nothing on the laptop is exposed. | Safer for a laptop behind a home router, but it reverses the approved "field hands work to office" shape. Recorded as the natural next transport, not built. |

The owner chose Outlast with the farm as the demo workload. Approach A is **(my call)**.

## 4. What gets built

Four parts, in one repository.

```text
outlast/            the library (durable jobs + A2A binding)
outlast/chaos/      the benchmark (failure injection, baselines vs Outlast)
examples/long_brief a 5-step agent job, run one-shot vs durable on real models
farmhand/           the application: field service + office service
```

```text
 Staff phones (Telegram, staff bot)            Owner (Telegram, owner bot)
        |                                                ^
        v                                                |
+------------- cloud host (always on) -----------+       |
| FIELD SERVICE                                  |       |
|  staff bot (long polling)                      |       |
|  Outlast OUTBOX (SQLite): one row per message  |       |
|  Outlast DELIVERER: submit, watch, reconcile   |       |
+----------------------|-------------------------+       |
                       | HTTPS (TLS in front) + bearer token
                       | OpenMinion A2A (call / job.start / job.status)
                       v                                 |
+------------- owner's laptop ---------------------------|------+
| OFFICE SERVICE                                         |      |
|  OpenMinion A2A server on 127.0.0.1                    |      |
|  Outlast WORKER + JOB STORE (SQLite, same file as the ledger) |
|  workflow ledger.ingest: read > validate > ground > second    |
|       read > compare > anomaly > approve (may wait) > commit  |
|  owner bot (long polling): approvals, queries, 19:00 summary  |
|  OpenMinion Agents on Cortensor Portal                        |
+---------------------------------------------------------------+
```

## 5. The library

### 5.1 Job store (worker side)

One SQLite file in WAL mode with `synchronous=FULL`. Tables:

- `jobs`: `job_key` (primary key), `sender`, `method`, `input_json`, `input_sha256`, `state`, `cursor` (index of the next step), `result_json`, `error_json`, `created_at`, `updated_at`, `next_run_at`, `lease_owner`, `lease_until`.
- `steps`: `job_key`, `seq`, `name`, `state`, `attempts`, `output_json`, `last_error_json`, `started_at`, `finished_at`, plus the OpenMinion `session_id`, `run_id` and `thread_id` of the turn that produced it.
- `effects`: `effect_key` (primary key), `job_key`, `step`, `receipt_json`, `applied_at`.
- `approvals`: `approval_id`, `job_key`, `digest`, `prompt_json`, `state`, `decided_by`, `decided_at`.
- `events`: append-only log of everything that happens to a job. It feeds the findings report. It never stores message text, tokens or keys.

Job states and every allowed move:

| From | To | When |
|---|---|---|
| (none) | `ACCEPTED` | Submitted and stored. |
| `ACCEPTED`, `RETRY_WAIT` | `RUNNING` | A worker thread takes the lease. |
| `RUNNING` | `RETRY_WAIT` | A step failed in a retryable way and has attempts left. |
| `RUNNING` | `WAITING_APPROVAL` | A step asked for a human decision. |
| `WAITING_APPROVAL` | `RUNNING` | The decision arrived. |
| `RUNNING` | `DONE` | The last step committed. Final. |
| `RUNNING`, `WAITING_APPROVAL` | `REJECTED` | Invalid input, or a human said no. Final. |
| `ACCEPTED`, `RUNNING`, `RETRY_WAIT`, `WAITING_APPROVAL`, `DEAD` | `CANCELLED` | Cancelled. Final. A step already running finishes its current attempt; its output is discarded. |
| `RUNNING`, `RETRY_WAIT` | `DEAD` | A step ran out of attempts and its exhaustion rule is "dead". |
| `DEAD` | `ACCEPTED` | An operator requeued it. Attempt counters for unfinished steps reset; finished steps stay finished. |

`DONE`, `REJECTED` and `CANCELLED` are final. `DEAD` is a resting state, not a final one.

### 5.2 Workflows and steps

A job type is an ordered list of named steps. Each step is a Python function that takes a context and returns JSON-serialisable output.

```python
from outlast import workflow, step

@workflow("ledger.ingest")
class Ingest:
    @step(max_attempts=60, on_exhausted="dead")
    def read(ctx): ...         # one model turn
    @step
    def validate(ctx): ...     # code only
    @step
    def commit(ctx): ...       # side effect, exactly once
```

Rules:

- A step's output is committed before the next step starts. On resume, committed steps are skipped and their saved output is handed to later steps. A model turn whose step has committed is never run again.
- A step may run more than once: the process can die mid-step, or between a model turn returning and the step committing. Its commit happens once.
- `ctx.effect(effect_key, fn)` runs a side effect at most once. When the effect writes to the same SQLite file as the job store, the effect, its receipt and the step's completion commit in one transaction: exactly once. When the effect is external (a Telegram message, an HTTP call), it is at-least-once, the stable `effect_key` is passed downstream, and the remaining duplicate window is documented and measured.
- `ctx.wait_for_approval(digest, prompt)` parks the job in `WAITING_APPROVAL`. It resumes when a decision for that exact digest is recorded, including after a restart.
- `ctx.agent_turn(agent_factory, message, ...)` wraps `Agent.run`, records the OpenMinion ids, timing and outcome in `events`, and classifies the error.

**Budgets are attempt counts, not clock time.** Each step has `max_attempts`; an attempt is used only when the step is actually tried. Time spent with the worker stopped, the laptop asleep, or the job waiting for a person uses no budget. There is no wall-clock job deadline.

Each step also has an exhaustion rule, which needs no model:

- `on_exhausted="dead"`: the job becomes `DEAD`.
- `on_exhausted="skip"`: the step commits a marker output (`{"skipped": true}`) and the workflow continues; later steps decide what a skip means.

Defaults **(my call)**: model steps get 60 attempts; code steps get 5; backoff is exponential from 5 s doubling to a 5-minute cap with full jitter. All configurable per step. Tests use a scalable clock so nothing sleeps for real minutes.

Error classes:

| Error | Treatment |
|---|---|
| `ProviderError` (5xx, 429, connection, timeout, tool-contract 502), `TurnTimeoutError` | Uses one attempt. Retry with backoff. |
| `AgentOutputValidationError` | Uses one attempt. From the third such failure in a step, the step's fallback prompt is used (plain "reply with only this JSON", validated in code). |
| Step raises `Reject(reason)` | Job becomes `REJECTED`. |
| Any other exception | Uses one attempt. After 5 of these in one step, the job becomes `DEAD` regardless of the exhaustion rule. |

### 5.3 Worker

- A thread pool runs jobs. Default size 2 for model-heavy workflows **(my call)**, configurable.
- **One worker process per store, enforced.** The worker takes an exclusive operating-system lock on a lock file beside the store and refuses to start without it.
- Each worker process has a fresh instance id. A running job's lease names that id.
- **Recovery after a kill.** Holding the lock proves no other worker is alive, so on start every lease naming a different instance id is void and those jobs are requeued at once, without waiting for a lease to expire. The job's input was stored at acceptance, so nothing needs the sender to resend. This is what stock A2A lacks (B2, B3).
- **Recovery after a suspend** (a closed laptop): the process is frozen, not restarted. On wake, due times are compared with the wall clock, so everything due runs; in-flight model calls fail on their dead connections or their turn timeout and are retried as ordinary step failures; the lease heartbeat resumes.

### 5.4 Binding to OpenMinion A2A

All imports from `openminion.modules.a2a` live in one file, `outlast/a2a_adapter.py`. That module is documented in `docs/a2a-remote.md` but is not on OpenMinion's list of stable imports, so it is isolated and covered by canary tests (section 9).

The worker registers one agent with `A2ARuntime.register_agent(agent_id, capabilities, handler, job_handler=...)`.

The durable job store is the truth. A2A carries messages to and from it. Each A2A primitive is used for what it does correctly on 0.1.27:

| Operation | A2A message | Role |
|---|---|---|
| Submit | `call`, method `outlast.submit` | **Correctness path.** Stores the job durably and returns at once. |
| Status | `call`, method `outlast.status` | **Correctness path.** Returns the durable state for a `job_key`, or `UNKNOWN`. |
| Cancel | `call`, method `outlast.cancel` | Correctness path. |
| Watch | `job.start`, method `outlast.watch`, then `job.status` | **Live view only.** Never needed for correctness. |

Why submit is a `call` and not a `job.start`: A2A's job replay ignores the sender and the arguments (B4) and runs before any handler of ours, so a job-based submit cannot detect a conflicting duplicate. Calls bind replays to sender and arguments since #670.

Rules for the correctness path:

- **A2A keys carry an attempt number**, because A2A caches a failed call or job under its key for good (B1). Submit uses `"<job_key>~s<n>"`, cancel `"<job_key>~c<n>"`, and each status poll a fresh `"<job_key>~q<uuid>"`. `n` goes up only after an attempt returned an error; after a timeout or a dropped connection the same `n` is reused, so A2A returns the stored or in-progress answer instead of running the handler twice. Outlast's own `job_key` is the real identity.
- **Handlers return results, they do not raise.** A raised error is cached by A2A as a permanent failure with only its message. Conflicts and unknown keys come back as ordinary results with a `state`.
- **Every response echoes `job_key`, `input_sha256` and `sender`,** and the sender checks them against its own record. A mismatch puts the outbox row in `CONFLICT`. The worker makes the same check on submit: an existing `job_key` with a different `input_sha256` or sender returns `state: CONFLICT` and changes nothing. This covers B4.

Rules for the live view:

- The watch handler waits only while the job is `RUNNING`, for at most 120 seconds **(my call)**, then returns a snapshot. A job that is queued, backing off, or parked returns at once. So open watches are bounded by the worker pool size, far below A2A's 8 job threads, and A2A's in-memory queue never holds unaccepted work.
- One watch per job: a new watch for a job makes the older one return.
- A **heartbeat keeper** thread updates `heartbeat_at`, `current_step` and `progress` on the A2A job records of open watches every few seconds, through the public `runtime.list_jobs()` and `runtime.state_store.update_job()`. This covers B5; a spike confirmed it on 0.1.27.
- If a watch fails, ends, or cannot be opened, the sender falls back to status polling. The benchmark runs with the live view on and off to show that the results do not depend on it.

Each status poll leaves a row in A2A's idempotency table, because A2A has no read-only message type. Polling is therefore backed off (5 s to a 5-minute cap; 10 minutes for parked or dead jobs), and the row growth is measured and reported as a finding.

### 5.5 Outbox and deliverer (sender side)

- `outbox.submit(job_key, method, input)` is a local durable write that returns at once. Same key and same input is a no-op. Same key and different input raises.
- The deliverer loop takes due rows and submits, watches or polls, with backoff and jitter. It has no deadline: it keeps trying to reach the worker for as long as it takes. All of its state is in SQLite, so a killed sender carries on where it stopped.
- Outbox states:

| State | Meaning |
|---|---|
| `QUEUED` | Not yet confirmed as accepted by the worker. |
| `ACCEPTED` | The worker confirmed it holds the job with a matching hash. The input text is cleared from the outbox now and only its digest is kept. |
| `PARKED` | The worker reports it is waiting for a person. Polled slowly. |
| `DEAD` | The worker reports it needs attention. Polled slowly; returns to `ACCEPTED` if the job is requeued. |
| `DONE`, `REJECTED`, `CANCELLED` | Final. |
| `CONFLICT` | The worker holds a different job under this key. Final; needs an operator. |

- Callbacks: `on_final(job_key, outcome)` fires for final states, and `on_attention(job_key, state)` fires when a job parks or dies. Both are at-least-once and keyed by `job_key`.
- If the worker has been unreachable for longer than a set time (default 2 hours), an optional alert callback fires once per outage.

### 5.6 What "exactly once" means here

| Thing | Guarantee |
|---|---|
| Accepting a job | Exactly once per `job_key`. |
| Running a step | At least once. |
| Committing a step's output | Exactly once. |
| A side effect in the job store's own SQLite file | Exactly once. |
| A side effect on an outside system, including Telegram messages | At least once, with a stable key passed along where the receiver supports one. |
| Model inference | At least once. A turn can repeat only if the process dies before its step commits. |

Stated limits: crash safety is tested with `SIGKILL` and process suspension, not power loss; one worker per store; A2A is plain HTTP and relies on TLS in front of it.

## 6. The benchmark (`outlast.chaos`)

Purpose: turn "it is more reliable" into numbers anyone can reproduce.

**Three arms on the same seeded schedule of faults**

- Baseline 1, same-key retry: OpenMinion A2A jobs with the retry rule its docs give for calls. `job.start`, poll `job.status`, and on failure retry with the same idempotency key.
- Baseline 2, fresh-key retry: the same, but on failure retry with a new key. This is what a developer does after finding that baseline 1 never retries.
- Outlast, run twice: live view on and off.

Both baselines get a simple persisted to-do list on the sender and re-drive unfinished jobs after a sender kill, so they are not losing merely for lack of one. The baselines are labelled as our reading of the docs, since the docs do not state a retry rule for jobs (upstream draft U4).

**Fault injectors**

| Injector | What it does |
|---|---|
| Flaky provider | An OpenAI-compatible proxy in front of the model. It injects failures and delay at a fixed rate, or replays `research/portal-stats-7d-2026-12-17.json`: each hour's real failure share and latency, with the clock sped up. |
| Process killer | `SIGKILL` on the worker or the sender at seeded moments, including mid-step and between an effect and its commit (through a test-only crash hook). |
| Suspender | `SIGSTOP` then `SIGCONT` on the worker, standing in for a closed laptop. |
| Partition | A TCP proxy between sender and worker that drops or stalls traffic. |
| Bystander | Runs `a2actl agents list` against the worker's A2A store on a timer (B5). |
| Duplicator | Submits some keys two or three times, and some keys again with different input. |

**Oracle.** A separate ground-truth record of what each job should have done. At the end every job is classed as completed, lost, duplicated, wrong (applied with the wrong input), or stuck.

**Output.** `runs/chaos/<run-id>/report.json` and a Markdown table, with seeds, versions and fault settings recorded.

**Honest labels.** The replay uses Cortensor's published hourly totals, not individual request traces, and is labelled a simulation. Live runs are reported separately.

## 7. First real agent: `examples/long_brief`

A five-step agent job (plan, three sections, check) with a model turn per step. It runs two ways on the same provider: one shot (five turns in a row, any failure ends it) and as an Outlast job. Run 20 times each on the stand-in model, on Groq (`gpt-oss-20b`, same weights as Portal's `oss-20b`, to separate network trouble from model trouble) and on Cortensor Portal.

It reports the completion rate, time to finish, model requests made, attempts used per step, and turns saved by not recomputing. This is the direct, live answer to "does waiting and checkpointing help on Cortensor", and a template other Cortensor builders can copy.

**Lean profile.** A separate OpenMinion config per provider, each in its own `OPENMINION_HOME` so the user's global config is never touched (avoids issue #1209). The Portal profile raises the turn timeouts above OpenMinion's defaults (`brain_turn_timeout_seconds` 300, `chat_turn_timeout_seconds` 90) and switches off whatever of reflection, freshness checks and memory capture can be switched off. The builder finds the working switches; the acceptance test counts requests per turn at the stub and records before and after. This matters: if a turn needs four requests and each succeeds 46% of the time, about 1 turn in 20 succeeds (arithmetic, not a measurement). The live runs replace that estimate with a measured turn success rate, and the default attempt budget is tuned from it.

## 8. The application: Farmhand

Poultry-farm staff send daily reports in plain English or Nigerian Pidgin, such as "12 birds die for pen 3, we use 4 bag feed, sell 20 crate 4800 each". The owner gets a trustworthy ledger, alerts on anything unusual, and a 19:00 summary.

### 8.1 What the ledger holds (my call; to be checked with the farm contact)

One staff message can contain several events. Five event types:

| Event | Fields |
|---|---|
| `mortality` | pen, count |
| `feed` | bags, pen (optional) |
| `collection` | crates of eggs, pen (optional) |
| `sale` | crates, unit price, customer (optional), paid or on credit |
| `payment` | customer, amount |

Farm facts held in the application database, not in agent memory: pens with flock size, usual price range per crate, known customers. Money is stored as whole naira. Totals, mortality rates and what each customer owes (credit sales minus payments) are always computed in code from ledger rows.

### 8.2 Field service (cloud host)

Staff bot by long polling. Each message becomes `outbox.submit("tg:<chat_id>:<message_id>", "ledger.ingest", {...})`, and staff get "received ✅" at once. Later they get "recorded: …", "owner asked to check", or "could not be read, owner informed".

### 8.3 Office service (owner's laptop)

The ledger tables live in the same SQLite file as the job store. Workflow `ledger.ingest`:

| Step | Kind | Attempts, then | What it does |
|---|---|---|---|
| `read` | model | 60, dead | Intake `Agent` with `output_type=ReportDraft` (a list of events). Fallback prompt: plain JSON validated with pydantic. |
| `validate` | code | | Pens and customers exist or are flagged as new, quantities and prices in range. Invalid input becomes `REJECTED` with a reason. |
| `ground` | code | | Every number in the draft must be found in the message text after normalising digits, separators, "k" and common number words. Ungrounded numbers are flagged. |
| `second_read` | model | 8, skip | An independent reading by a `subagent()` with a different prompt and read-only tools (`get_pen_history`, `get_usual_prices`), returning its own `ReportDraft`. |
| `compare` | code | | Field-by-field equality of the two readings. Outcome: `agree`, `differ` (with the differing fields), or `single_read` when the second reading was skipped. |
| `anomaly` | code | | Rules such as mortality above twice the pen's 7-day average, or a price far from usual. |
| `approve` | wait | | Runs when anything is ungrounded, the readings differ, or an anomaly fired. The owner sees the message, the reading, and what was flagged, with Approve and Deny buttons. The job parks. |
| `commit` | effect | | Writes the events with `ctx.effect`. A `UNIQUE` constraint on `job_key` in the ledger is a second guard. |

Invariants:

- A number is recorded without the owner only when code has found it in the message (`ground`) and, where a second reading exists, both readings agree on what it means (`compare`).
- A record with one reading only, fully grounded and with no anomaly, is committed and marked `single_read`, and the daily summary lists how many there were **(my call)**. A setting, `single_read_policy = "ask_owner"`, sends them to the owner instead.
- No model step in `ledger.ingest` has a tool that writes.
- A waiting approval never expires and is never decided automatically. The owner is reminded after 2 and 12 hours, and waiting records appear in `/jobs` and in the summary.
- Every model step has an exhaustion path that needs no model: `second_read` is skipped; `read` makes the job `DEAD`, and the owner receives the original text with the choice to retry or enter it by hand; the summary falls back to plain text.

### 8.4 Owner bot

Telegram allows one poller per bot token, and the two services are on different machines, so there are two bots **(my call)**: the staff bot runs in the field service and the owner bot in the office service.

- Commands answered by code alone: `/today`, `/pen <n>`, `/owing`, `/jobs`, `/retry <id>`, `/enter <id> <text>` (submits the owner's own wording as a new report that replaces a dead one).
- **Owner assistant** (free text): an OpenMinion `Agent` with one session per owner and read-only ledger tools answers questions such as "how many birds died this week?". It has one write tool, `propose_correction(record_id, field, new_value, reason)`. OpenMinion's `approval_callback` shows the owner the exact change with Approve and Deny buttons and waits up to 10 minutes; no answer means deny. This is the one place a model can author a ledger value, and the owner sees and approves that exact value.
- The write-up contrasts the two kinds of approval: OpenMinion's, which works while a person is present in the turn, and Outlast's, which can wait for hours and survive restarts.

### 8.5 Other parts

**Chat is behind an interface.** A `ChatTransport` with a Telegram implementation and a scripted one driven by a file, so the whole application runs in tests and in the no-keys demo.

**Daily summary.** A job `summary.daily` with key `summary:<date>`, so the job runs once per day across restarts. On start the office service catches up if 19:00 Africa/Lagos has passed and today's summary does not exist. Numbers come from the ledger; the model writes the wording; every number in the text is checked against the ledger before sending; a plain deterministic summary is the fallback. The Telegram message is at-least-once: it can repeat only if the process dies between sending and recording the receipt. Outlast's own timer triggers the job. OpenMinion's cron is exercised as a probe and its behaviour recorded (open issues #1221, #1239, #1240).

**Memory.** OpenMinion memory is tested as a building block: reading accuracy and requests per turn with it on and off.

**Fixtures.** The builder writes about 30 synthetic Pidgin and English messages with expected events in `tests/fixtures/`, used to measure reading accuracy per provider. Real messages from the farm contact are added only with consent and with names removed.

## 9. Testing

- Unit tests for the job store and state machine.
- Property-based tests (Hypothesis): for random sequences of submissions, failures and crash points, each job's ledger effect is applied at most once, and exactly once after faults stop.
- Subprocess tests that `SIGKILL` real processes at every crash hook, and that suspend and resume the worker with `SIGSTOP` and `SIGCONT` while connections are cut.
- Integration tests with the real `openminion==0.1.27` package against the stub model server and two processes over real HTTP.
- **Upstream canaries:** tests that assert B1–B5 still reproduce on the pinned OpenMinion. When a new release fixes one, its canary fails and points to the workaround that can be removed. These grow out of `research/a2a-job-repro/`.
- Live tests are marked and skipped without keys.

## 10. Reproducing it (for judges)

- `make demo-offline`: no keys, no accounts. Starts the stub model, both services on one machine, plays a scripted chat, runs a small benchmark, prints the table. Target: under 10 minutes from clone.
- `make chaos`: the full offline benchmark.
- `docker compose up`: both services in containers on one machine.
- Live modes (Groq, Portal, Telegram, two machines) are documented with `.env.example`.
- Pinned: Python 3.12, `openminion==0.1.27`, a lock file.

## 11. Upstream contributions

Drafts live in `docs/upstream/`, each with a minimal offline repro, version, expected against actual, and impact.

| Draft | Subject | Proposed fix |
|---|---|---|
| U1 | `job_start` ignores changed arguments and sender on key reuse (B4) | Bind job replays to sender and arguments, as #670 did for calls. Small. |
| U2 | No heartbeat while a job runs, so a second runtime fails a live job and discards its result (B5) | Heartbeat during `_run_job`. Small. |
| U3 | Read-only `a2actl` commands run stale-job recovery as a side effect (B5) | Run recovery only in `serve`. |
| U4 | A failed or stale job is permanent for its key, and the docs describe retry rules for calls only (B1, B2) | Design question for maintainers, with a docs fix either way. |
| U5 | Jobs not yet started are failed on restart, and the job input is not stored (B3) | Enhancement proposal. |
| U6 | No read-only message type: every status read needs an idempotency key and leaves a row | Enhancement proposal, with measured row growth. |
| — | Requests per turn (B6) | Evidence added to existing issue #777, not a new issue. |

Process: search for duplicates again on the day; file U1 and U2 first; ask whether a fix is in scope before opening a pull request, as `CONTRIBUTING.md` requires; record everything in `UPSTREAM.md`. **Nothing is posted to GitHub without the owner's go-ahead.**

## 12. Evidence and submission

- `outlast report` turns the `events` log into the tables for the notes: per provider turn success rate, requests per turn, p50 and p95 latency, error types, attempts per step, time to completion, and A2A outcomes.
- `BUILDING_BLOCKS_TESTED.md`: each block, what worked, what did not, with links to tests and runs.

| Building block | Where it is exercised |
|---|---|
| Agent execution | every model step |
| Models | Portal `oss-20b` and `gemma4`, Groq control, offline stub |
| Tools | read-only history tools in `second_read` and the owner assistant; `propose_correction` write tool |
| Permissions | `approval_callback` on `propose_correction`, with the owner approving the exact change |
| Sessions | one session per staff member and per owner; ids stored beside steps |
| Memory | on/off measurement |
| Skills | one `SKILL.md` for the second-reading procedure, measured for whether it is picked up |
| Tasks and scheduling | daily summary; OpenMinion cron probe |
| Delegation | second-reading `subagent()`; A2A between machines |
| Diagnostics | `result.metadata`, `result.stats`, A2A audit trace |

- `WHAT_WE_LEARNED.md`, `UPSTREAM.md`, `DEMO_SCRIPT.md`, `README.md`, MIT licence.
- Submission is a pull request to `cortensor/community-projects` adding `apps/outlast/` (with `README.md`, `STATUS.md`, `RELEASE.md` and a `PROJECTS.yml` entry, as that repository requires), a standalone public repository, and the DoraHacks BUIDL page.
- External services are disclosed: the cloud host, the tunnel, Telegram, Groq.

**Demo video (1–5 minutes).** The table of stock against Outlast; a staff message in Pidgin; "received"; the laptop is closed and the cloud host redeployed mid-job; the laptop reopens; the record appears once; the owner approves an anomaly from Telegram; `a2actl agents list` fails to kill the job; the 19:00 summary; the live Portal numbers.

## 13. Build order

Each milestone ends with passing tests. From M4 onward the repository is a complete entry at every milestone, and later ones add to it.

| # | Milestone | Done when |
|---|---|---|
| M0 | Project skeleton, pins, stub model server, isolated `OPENMINION_HOME` helper, upstream canaries, upstream drafts U1–U6 written | Canaries reproduce B1–B5 from `pytest`. |
| M1 | Job store, workflows, steps, budgets, effects, approvals, worker, lock, recovery (one process, no A2A) | Unit, property, `SIGKILL` and suspend tests pass. |
| M2 | A2A binding: submit, status, cancel; outbox and deliverer; then the live view and heartbeat keeper; over real HTTP between two processes | Each of B1–B5's scenarios ends with the work recorded once through Outlast. Duplicate, conflict, sender-kill, partition, suspend and bystander tests pass. |
| M3 | Benchmark, offline | Outlast shows 0 lost and 0 duplicated across at least 1,000 jobs and 3 seeds, with the live view on and off. Both baselines' numbers are reported as measured. |
| M4 | `long_brief`, lean profiles, findings report, live runs on Groq and Portal | Requests per turn measured. One-shot against durable results recorded for each provider. |
| M5 | Farmhand office workflow with scripted chat and fixtures | End-to-end offline run. Reading accuracy per provider recorded. |
| M6 | Telegram bots and commands | A live conversation on real Telegram. |
| M7 | Dockerfile, compose, cloud host plus a stable HTTPS address for the laptop, live two-machine failure demo | Duplicate send, laptop closed and reopened, redeploy mid-job: each recorded once, with logs. |
| M8 | Daily summary, owner assistant, cron probe, memory and skill measurements | Summary job runs once per day across restarts. Probe results recorded. |
| M9 | Notes, README, demo script, submission layout | A fresh clone passes `make demo-offline`. Checklist complete. |

Upstream work starts at M0 and runs alongside.

**Who runs the live steps.** Everything that needs no keys is built and run by the builder. Live steps in M4, M6 and M7 are run by the builder once the owner has put the keys in a local `.env` (never committed); each also has a short runbook so the owner can run it.

**Stretch, only after M9:** an OpenMinion manifest plugin exposing `plugin.outlast.submit` and `plugin.outlast.status` as tools; backoff that reads Cortensor's public status feed and waits out incidents; a read-only status page; a pull transport (approach E); office-to-field jobs so one bot serves everyone.

## 14. Known risks

- **Portal access.** Live Portal numbers need a key. If none arrives, the Portal rows are reported as not run. Nothing is simulated in their place.
- **Turn success on Portal is unknown and may be low.** Many records may then get one reading only, and some messages may go dead and need the owner. That is reported as measured, and the attempt budgets are tuned from it.
- **The A2A Python module is not a stable import.** It is isolated in one file and guarded by canaries. The `a2actl` command is on OpenMinion's supported list.
- **The laptop's A2A server is reachable through its public HTTPS address.** The server checks the bearer token before reading a request body, binds to 127.0.0.1, and sits behind TLS. Its other hardening gaps are open upstream (#1046).
- **Another entrant may report the bugs first.** Mitigated by filing early. The bonus needs a maintainer's acknowledgement.
- **Comparable entries.** `commitseam` and `minion-relay` cover crash and provider failure on one machine; `daily-financial-agent` is a live Telegram ledger; `night-shift` sets the quality bar with a 7-day unattended run. None uses A2A or spans two machines.

## 15. What the owner must provide

- A Cortensor Portal key, and a request in the Cortensor Discord for Gemma4 access.
- A Groq key for the control runs.
- Two Telegram bot tokens from @BotFather, and the owner and staff chat ids.
- A cloud host for the field service (Railway Hobby with a Volume was discussed).
- A stable public HTTPS address for the laptop. A `cloudflared` quick tunnel changes its address on every start, so one of: a Cloudflare named tunnel (needs a domain on Cloudflare), Tailscale Funnel, or an ngrok static domain. The code only needs the address in `OFFICE_URL`.
- A check of section 8.1 with the farm contact, and real farm messages with their consent.
- A go-ahead before anything is posted to GitHub or DoraHacks, and the demo video recording.

## 16. Left to the builder

File and module layout inside each package; exact SQL; names of config switches for the lean profile; the stub server's scripting format; prompt wording; the number-normalising rules in `ground`; the Hypothesis strategies; the report's layout; container details.

## 17. Changes after independent review (2026-12-18)

A reviewer with no part in the design read it as the builder. What changed:

1. **Submit moved from an A2A job to an A2A call.** A job-based submit could not detect a conflicting duplicate (B4 acts before our handler runs). A2A jobs are now used only for an optional live view. Responses echo the key, hash and sender, and the sender verifies them.
2. **A2A keys carry attempt numbers, and handlers never raise,** because A2A caches a failure under its key for good.
3. **Budgets became attempt counts.** The 24-hour deadline is gone; a laptop that is off for a day no longer kills jobs.
4. **Recovery was redefined** around an exclusive lock and worker instance ids, so jobs resume immediately after a kill, and a suspended laptop is covered and tested.
5. **The live view is bounded,** so network flaps cannot pile up open jobs on the worker.
6. **"Never twice" was narrowed to what is true:** exactly once for the ledger, at least once for messages to people.
7. **Reading a message is now checked by code,** not by a second model's opinion: numbers must appear in the message, and two independent readings must match.
8. **No model in the ingest workflow has a write tool.** The one model-reachable write is an owner-requested correction the owner approves in full.
9. **The state tables are complete,** including cancel, conflict, and requeue from dead.
10. **The ledger's contents are defined,** and the fixtures have an author.
11. **A second baseline was added** to the benchmark so the comparison is not a strawman.
12. **The laptop needs a stable HTTPS address;** a quick tunnel is not enough.

## 18. Changes after the final code review (2026-12-18)

A second reviewer, with no part in the build, read the finished M0–M3 code. What changed in the design:

1. **An effect's receipt belongs to its job.** Receipts are keyed by `(job_key, effect_key)`. With the key alone, a second job using the same effect key was handed the first job's receipt and ended `DONE` with nothing written. The store upgrades an older file on open and refuses one written by a newer layout.
2. **A local effect cannot end the transaction it runs in.** While its function runs, SQLite refuses `COMMIT`, `ROLLBACK` and `BEGIN` on that connection (`with conn:` commits), so the write cannot land without its receipt. If the transaction is gone anyway, the job goes `DEAD` at once and is not run again. A model call after a local effect in the same step is refused, because the store's write lock is held until the step commits.
3. **The input hash is taken after one pass through JSON,** so input with non-string keys hashes the same on both machines.
4. **Every claim has its own name,** `<worker instance>:<claim>`, a worker instance is new at every start, and a step can only be committed at the job's current position. A step still running after a stop, or after an operator requeued its job, cannot commit over the thread that holds the job now. `lease_until` is informational: nothing times out on it.
5. **A stored job whose workflow no longer matches goes `DEAD` with the reason** (a step it had reached is gone or renamed), instead of failing in a loop. Steps added after the ones it has reached are fine.
6. **Errors inside the worker are retried with backoff and then rest the job as `DEAD`;** an exception that is not an `Exception` (a cancelled coroutine, `SystemExit`) counts as a failed attempt like any other.
7. **Sender side:** a row is read again before it is handled and is taken for sending only if still queued, so a job cancelled before it was sent stays cancelled; a settled row never changes state; the first answer that never comes ends the tick; input the worker refuses is kept on the sender, since the worker stored nothing; a due time no backoff could have set counts as due; a client that speaks under another name than the outbox is refused at construction.
8. **The A2A endpoint refuses to listen beyond loopback unless told `public=True`,** which says a tunnel or TLS proxy stands in front of it.
9. **The benchmark report** now states the effect mode it measures, the timeouts and deadline in force, what the workload leaves out, and in words whether the hand-built stock arm matched Outlast. It also says that real work (starting a process, writing to disk) is not sped up, so every real second counts as many simulated seconds as the clock speed, in every arm.
10. **The benchmark's default clock speed is 300, not 600.** OpenMinion's A2A layer takes its stale-heartbeat limit in whole real seconds, never less than one. At ×300 one real second is 300 simulated seconds, the limit OpenMinion ships with, so the stock arms are judged under their own default. At ×600 they were given twice that: kinder to a long job that a second process would fail, slower to learn that a job had died.

