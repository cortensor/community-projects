<h1 align="center">Outlast</h1>

<p align="center"><b>Durable agent jobs for the OpenMinion Python SDK, for a network where an answer takes minutes and may not come.</b></p>

<p align="center">
  <a href="https://github.com/martinvibes/outlast/actions/workflows/ci.yml"><img alt="ci" src="https://github.com/martinvibes/outlast/actions/workflows/ci.yml/badge.svg?branch=main" /></a>
  <img alt="Python 3.12" src="https://img.shields.io/badge/python-3.12-0B0B0A" />
  <img alt="openminion 0.1.27" src="https://img.shields.io/badge/openminion-0.1.27-0B0B0A" />
  <img alt="Cortensor Hackathon 5" src="https://img.shields.io/badge/Cortensor-Hackathon%20%235-E9B949" />
  <img alt="MIT licence" src="https://img.shields.io/badge/licence-MIT-1F8A4C" />
</p>

<p align="center">
  <a href="https://youtu.be/M0lx5_K_IOs"><b>Demo video</b></a> ·
  <a href="#run-it"><b>Run it in 30 seconds</b></a> ·
  <a href="#what-was-measured"><b>Measurements</b></a> ·
  <a href="WHAT_WE_LEARNED.md"><b>What we learned</b></a> ·
  <a href="UPSTREAM.md"><b>Bugs found</b></a> ·
  <a href="#see-it"><b>Screenshots</b></a>
</p>

<p align="center">
  <a href="https://youtu.be/M0lx5_K_IOs"><img src="docs/media/video.jpg" width="100%" alt="Outlast: durable jobs for OpenMinion agents. Watch the demo video on YouTube" /></a><br/>
  <sub><b><a href="https://youtu.be/M0lx5_K_IOs">Watch the demo video</a></b> (2 min 12 s): the problem, one real run of <code>make demo</code>, the measurements, and one night live on Cortensor.</sub>
</p>

Outlast makes each agent turn a checkpointed step of a job. The job survives failed requests, slow turns, a killed process, a restart, a cut link between two services, and a person who takes hours to approve something. A turn whose answer was saved is not asked again, and a result is written exactly once.

Built with the OpenMinion 0.1 Python SDK (`openminion==0.1.27`, Python 3.12) for Cortensor Hackathon #5.

- **Demo video:** https://youtu.be/M0lx5_K_IOs (2 min 12 s). The same file is in the repository, [docs/demo/outlast-demo.mp4](docs/demo/outlast-demo.mp4), and [docs/demo/README.md](docs/demo/README.md) says where each claim in it comes from
- **Run it:** `uv sync && make demo`, about 30 seconds, no key, no network ([below](#run-it))
- **Hackathon entry:** pull request [cortensor/community-projects#291](https://github.com/cortensor/community-projects/pull/291), DoraHacks page https://dorahacks.io/build/55475
- **Licence:** MIT

> Offline and live results are kept apart on this page, and each one links to its data.

## The problem

Cortensor's public Portal statistics for the week to 2026-12-17 show 54.0 % of 3,076 requests failing, and OpenMinion's `cortensor-portal` preset sends each request once, with no retry. If answers failed at that rate, a script that needs five in a row would finish about one run in eight (12.7 % by arithmetic on the week's hourly figures; 11 of 120 in our offline replay of them).

**Our first live run corrected that picture.** For the three quarter hours it ran in, the Portal's statistics count 23 requests and 10 failures, and they are exactly our own 23. Every answer request was answered. Every failure was a second request that OpenMinion adds to each turn, refused with HTTP 502. So the public failure share is not the share of answers lost. Answers were lost in other ways: three of 13 came back empty, each took 69 to 145 seconds, and minutes later the Portal reported a disruption in which requests timed out after seven minutes. A script that needs five answers in a row is fragile on that, and a crash in the middle throws away the turns that had already answered.

## 60-second tour for judges

1. **Watch** the [demo video](https://youtu.be/M0lx5_K_IOs), 2 min 12 s.
2. **Run** `uv sync && make demo`: about 30 seconds, no key, no network. It kills the office service in the middle of the work, and exits 0 only when every report is in the ledger exactly once and no saved model turn ran again.
3. **Read three results** ([What was measured](#what-was-measured)):
   - Offline, a five-turn agent job finished 11 of 120 times as a plain script and 120 of 120 times as an Outlast job.
   - Offline, 3,000 jobs between two services, under process kills, freezes and link cuts, were each recorded exactly once.
   - Live on Cortensor, one Outlast job finished its brief, 5 of 5 turns in 24 tries, through an outage of the Portal, a restart of its worker and a sleep of 3 hours 31 minutes of our own laptop. The plain script on the same brief kept nothing. One brief is not a rate.
4. **Check the findings**: eight things to report in OpenMinion 0.1.27, each with a reproduction and a test that fails once upstream fixes it ([UPSTREAM.md](UPSTREAM.md), [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md)). They are drafted, not filed.
5. **See what is not done**: [Not done](#not-done) and [STATUS.md](STATUS.md).

## What is here

This repository holds three things:

- **Outlast**, the library: about 3,500 lines of Python on OpenMinion and SQLite ([outlast/](outlast)).
- **Farmhand**, an application built on it: staff of a poultry farm report in English or Nigerian Pidgin, and the reports become a ledger the owner can trust ([examples/farmhand](examples/farmhand)).
- **What building them showed about OpenMinion 0.1.27**: what worked, what broke and what should improve, each with an offline reproduction ([WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md)).

Where to look, by what the hackathon asks for:

| Asked for | Where |
| --- | --- |
| A working agent, shown running | `make demo`, below. CI runs it on every push |
| A video, 1 to 5 minutes | [On YouTube](https://youtu.be/M0lx5_K_IOs) (2 min 12 s). The same file: [docs/demo/outlast-demo.mp4](docs/demo/outlast-demo.mp4), with the source of each claim in [docs/demo/README.md](docs/demo/README.md) |
| OpenMinion as a meaningful part of the runtime | [SDK_WORKFLOW.md](SDK_WORKFLOW.md) |
| The building blocks tested, with bugs and rough edges | [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md) |
| What worked, what broke, what should improve | [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md) |
| Reproducible bugs | [UPSTREAM.md](UPSTREAM.md): eight drafted reports and two notes of evidence for existing issues, each with a script and a test that fails once upstream fixes it |
| Portal and Groq, live | [docs/results/live-portal.md](docs/results/live-portal.md), [docs/results/live-groq.md](docs/results/live-groq.md) |
| Measurements and their data | [docs/results/](docs/results) |
| What is not done | [STATUS.md](STATUS.md) |

## See it

<table>
  <tr>
    <td width="50%"><img src="docs/media/checkpoints.jpg" alt="Five agent turns as checkpoints, with the process killed after the second" /><br/><sub><b>Every agent turn is a checkpoint.</b> After a kill, the job starts again at the first turn that was not saved, not from the top.</sub></td>
    <td width="50%"><img src="docs/media/demo-pass.jpg" alt="The end of one run of make demo, with the checks it computes" /><br/><sub><b><code>make demo</code>.</b> The office is killed with four jobs unfinished. Seven of seven reports are in the ledger exactly once, and no saved turn ran again.</sub></td>
  </tr>
  <tr>
    <td><img src="docs/media/measured.jpg" alt="Offline: 11 of 120 finished as a plain script, 120 of 120 as an Outlast job; 3,000 jobs recorded exactly once" /><br/><sub><b>Measured offline.</b> A stand-in model at the Portal's public failure rates: 11 of 120 as a plain script, 120 of 120 as an Outlast job.</sub></td>
    <td><img src="docs/media/live.jpg" alt="Timeline of one job on Cortensor on 19 December 2026, from the outage to the finished brief" /><br/><sub><b>Live on Cortensor.</b> One job on <code>oss-20b</code>, through an outage of the Portal, a restart of its worker and a sleep of our laptop: 5 of 5 turns in 24 tries. One brief is not a rate.</sub></td>
  </tr>
</table>

The four pictures are frames of the [demo video](https://youtu.be/M0lx5_K_IOs), with the subtitle strip cut off. The terminal lines in it are copied from one real run of `make demo`.

## Run it

```bash
git clone https://github.com/martinvibes/outlast && cd outlast
uv sync       # needs uv (https://docs.astral.sh/uv/); installs Python 3.12 and every dependency, pinned by uv.lock
make demo     # about 30 seconds; no keys, no accounts, no network
```

`make demo` runs the whole application on one machine: two services that talk over OpenMinion A2A, real OpenMinion agent turns against a stand-in model that fails half of its requests on purpose, and a SIGKILL of the office service in the middle of the work. It ends with the ledger and with checks computed from it and from the office's job store. The exit code is 0 only when every report is in the ledger exactly once and nothing else is, the owner's stored decisions are what was recorded, and no model turn saved before the kill ran again after it. One run, abridged:

```text
== Setting up
  4.2s  demo         stand-in model on http://127.0.0.1:54722/v1: fails 50% of requests on purpose
  4.2s  demo         OpenMinion 'cortensor-portal' preset: the SDK sends each request once, no retry
  8.5s  demo         office service up (pid 97803), A2A on 127.0.0.1:54721

== Act 1: four reports, then the office is killed in the middle of the work
  8.5s  Ada          "Pen 1: 2 birds dead this morning. Collected 58 crates."
  8.5s  bot > Ada    received ✅
  ...
 11.0s  demo         office killed with SIGKILL (pid 97803): 4 of 4 jobs it holds are unfinished; model turns they had already saved: 1

== Act 2: staff keep reporting while the office is down
 11.0s  Bayo         "We sell 25 crate to Alhaji Musa, 4,700 each, him pay complete"
 11.0s  bot > Bayo   received ✅
 14.8s  demo         office started again (pid 97843)
 14.8s  Ada          "Mama Tunde buy 15 crate for 5000 each, she never pay"
 14.8s  bot > Ada    already received, not sent twice
 16.2s  bot > Ada    recorded: 15 crates sold to Mama Tunde at ₦5,000 = ₦75,000, on credit
  ...

== Act 3: a report the owner must see, a misreading, and a greeting
 24.1s  Bayo         "We don sell 18 crate, 4,600 per crate, cash"
 26.4s  bot > Bayo   owner asked to check
 26.5s  office         reading: 18 crates sold at ₦4,800 = ₦86,400, paid
 26.5s  office         because: sale unit_price 4800 is not in the message
 26.5s  office         because: sale unit_price: first reading 4800, second reading 4600
 26.5s  owner        Deny ❌
 27.0s  bot > Bayo   the owner checked this report and did not accept it. Nothing was recorded
  ...

== What happened
  reports sent by staff: 9 (one of them delivered twice)
  reports that should be in the ledger: 7; there exactly once and as written: 7; lost: 0; wrong: 0; recorded but should not be: 0
  model requests: 49 sent, 21 failed on purpose (43%); agent turns: 34 tried, 17 answered
  office killed 1 time with 4 jobs unfinished; model turns they had already saved: 1; of those, run again after the restart: 0
  owner asked 2 times: 1 approved and recorded, 1 denied and not recorded

  PASS: every report is in the ledger exactly once, or not at all, as it should be; what the owner
  decided is what was recorded; no model turn saved before the kill ran again.
```

Real in the demo: the OpenMinion agent turns, A2A over HTTP between two processes, the kill, the SQLite files. Stood in: the model (it answers from fixtures and misreads one price on purpose), the chat app, the owner, and the waits between tries, which are shortened so that the run fits in half a minute.

## What was measured

Two kinds of run, kept apart. **Offline**: a stand-in model on one machine, failing requests at the hourly rates of Cortensor's public week. That shows what the three ways of running an agent do at a given failure rate. It is not a forecast of the live Portal, where answers did not fail at the public rate (above), and it says nothing about how good a model's answers are. **Live**: Groq and the Cortensor Portal with keys on their free plans, on 2026-12-18 and 19.

### Offline

**A five-turn agent job run three ways**, behind the `cortensor-portal` preset, 120 briefs ([docs/results/long-brief-offline.md](docs/results/long-brief-offline.md)):

| | Plain script | Script restarted from the top | Outlast job |
| --- | ---: | ---: | ---: |
| Briefs finished | 11 of 120 | 113 of 120 | 120 of 120 |
| Model requests sent | 393 | 13,576 | 1,790 |

The middle column is the simplest retry: the same script started again from the top after each failure. A script that retries each turn itself and keeps the answers in memory would send about as many requests as the job. What it would not have is those answers after its process stops, which is what the kill in the demo and the next table are about.

**3,000 jobs between two services under process kills, freezes and link cuts** ([docs/results/chaos-offline.md](docs/results/chaos-offline.md)):

| | Recorded exactly once | Wrong | Failed | Model requests | 95th percentile, time to record |
| --- | ---: | ---: | ---: | ---: | ---: |
| Stock A2A background jobs, retried under the same key | 1,665 of 3,000 | 92 | 1,212 | 13,182 | 1,427 s |
| Stock A2A jobs under a careful hand-built layer | 3,000 of 3,000 | 0 | 0 | 24,426 | 3,286 s |
| Outlast | 3,000 of 3,000 | 0 | 0 | 19,564 | 2,041 s |

In the first row another 31 jobs were recorded but their sender was never told. Read the table plainly: a careful layer built by hand on stock jobs is as correct as Outlast. Outlast is that layer written once and tested, and against it Outlast made 20 % fewer model requests and had a 38 % shorter tail. Times are simulated seconds.

### Live

| Provider | What happened |
| --- | --- |
| Groq, free plan ([page](docs/results/live-groq.md)) | Every one of 57 requests was refused as too large (HTTP 413). OpenMinion sends about 45,000 bytes for one turn of an agent with no tools; the plan allows 8,000 tokens a minute. The measurement cannot run there |
| Cortensor Portal, `oss-20b`, a pilot of one brief ([page](docs/results/live-portal.md)) | All 13 answer requests were answered, in 69 to 145 seconds each. All 10 of the follow-up requests OpenMinion adds failed (HTTP 502). Five of six plan replies came back inside OpenMinion's own `respond` envelope, which a typed turn refuses. Neither the plain script nor the job finished the brief |
| Cortensor Portal, after the pilot ([the same page](docs/results/live-portal.md)) | The pilot's record showed two faults in how our own code read a reply, and the first farm message a third, in our prompt: a right reading came back under field names of the model's own. All are fixed, with the model's real replies as test fixtures, and the measurement was started again during a disruption the Portal reported itself. The page says how far it got |
| Cortensor Portal, the job and the plain script on one brief ([the same page](docs/results/live-portal.md)) | The Outlast job finished the brief at 06:36:30 UTC on 2026-12-19: 5 of 5 turns saved in 24 tries, the brief written once, no saved turn asked for again. On the way it met the Portal's outage (six timeouts in a row), a stop and restart of its worker, a sleep of 3 hours 31 minutes of our own laptop, whose battery ran out, and one answer our own check refused. The plain script made one request, got an HTTP 200 with no usable answer in it after 252.4 seconds, and ended with nothing kept. One brief is not a rate: the other five had not been begun. On `gemma4` the script's one request timed out and the job was on try 14 for its first turn at 06:16 UTC. The first of the 30 farm messages was read exactly, on the first try |

The live samples are small. The Portal's free plan allows 100 requests in any two hours and counts the ones that fail, and one turn is two requests.

## What building it showed about OpenMinion

The full account, with a test or script for every claim, is [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md). In short:

1. **A2A background jobs lose work in five ways** (a failed job is final for its key, queued jobs are lost on restart, a key reused with other arguments returns the old job, a running job gets no heartbeat, and read-only `a2actl` commands can fail another process's job). Direct A2A calls do not have these problems, so Outlast uses calls and keeps its own job store.
2. **The Portal preset does not retry**, by design and with a stated reason. We did not find what that means for an agent of several turns in the preset's notes or the documentation we read; the first table above is our measurement of it, offline, at the public failure rates. Live, the failures the Portal counted during our first brief were all one request OpenMinion adds itself (item 8), so those rates overstate how often an answer is lost.
3. **Agents that start at the same moment in one process break each other**: runs fail with `Alembic upgrade failed`, and the process can be killed by SIGBUS. This killed our own demo in 5 of 87 runs before we found it ([docs/results/demo-repeats.md](docs/results/demo-repeats.md)); our search of the upstream issues on 2026-12-18 found no report of it. Outlast now builds one OpenMinion runtime at a time, through the public `APIRuntime`, and hands it to the agent.
4. **One turn is two or three model requests, and eight when it calls one tool.** Nothing is retried on the Portal preset, and live each request took 69 to 145 seconds, so that decides how long a turn takes and whether it finishes.
5. **`output_type` validates the reply but never shows the model the schema** (upstream #853).
6. **A provider's error text is kept as it came.** If a provider repeats the key it was sent in an error, the key ends up in OpenMinion's state files in the home. Outlast removes secret values from every error text before it stores one ([outlast/redact.py](outlast/redact.py)); it does not touch OpenMinion's files. Neither Groq nor the Portal repeats the key in its 401 reply (asked with a made-up key). This one is not yet drafted as an upstream report.
7. **Live: the answer can come back inside OpenMinion's own envelope.** On the Portal's `oss-20b`, five of six plan replies were the arguments of OpenMinion's `respond` call, written as text. OpenMinion hands the whole object back as the answer (upstream #1219). A typed turn refuses it, and a type whose fields all have defaults accepts it as an empty value, with no error. Outlast opens the envelope and reads a refused reply in the same attempt, with no further request.
8. **Live: the follow-up request OpenMinion adds failed on every turn on the Portal**: 10 of 10, HTTP 502, 45 to 75 seconds and one request of the plan's allowance each (upstream #635 and #718). We found no setting that turns it off.
9. **Live: a turn is about 45,000 bytes on the wire** for an agent with 23 characters of instructions and no tools. Groq's free plan refuses that, and OpenMinion then sent the refused request nine times.

Eight reports (U1 to U8) and two notes of evidence for existing issues (#777 and #1219) are drafted in [docs/upstream/](docs/upstream) and listed in [UPSTREAM.md](UPSTREAM.md), each with a reproduction. None has been filed yet. Each has a canary test that fails when a new OpenMinion release fixes it:

```bash
make canaries                                                # 38 tests, about 4 minutes
uv run python docs/upstream/repro/u8_concurrent_agent_start.py   # one finding at a time
```

## How it uses the SDK

One piece of work followed through the SDK, stage by stage, is in [SDK_WORKFLOW.md](SDK_WORKFLOW.md). In short:

| OpenMinion building block | Where |
| --- | --- |
| `Agent`, `Agent.run(timeout_seconds=...)`, a new `session_id` per attempt | [outlast/agent_turn.py](outlast/agent_turn.py); every model step of both examples |
| `APIRuntime.from_config_path(...)` and `Agent(runtime=...)` | The same file: one runtime is built at a time, the turn runs on it, and it is closed after the turn |
| Typed output, `output_type=` a pydantic model | `Plan` and `Check` in [examples/long_brief/brief.py](examples/long_brief/brief.py), `ReportDraft` in [examples/farmhand/reading.py](examples/farmhand/reading.py) |
| `ProviderError`, `TurnTimeoutError`, `AgentOutputValidationError` | [outlast/errors.py](outlast/errors.py): try again, ask differently, or give up |
| A2A calls over HTTP with a bearer token and idempotency keys: `A2ARuntime`, `A2AHTTPServer`, `HTTPTransport`, `Envelope`, `SQLiteStateStore` | [outlast/a2a_adapter.py](outlast/a2a_adapter.py), the only file of the library that imports the A2A module (the benchmark's stock arms in [outlast/chaos/baseline.py](outlast/chaos/baseline.py) use it directly, to be measured against) |
| A2A background jobs | The same file, for an optional live view only, with a heartbeat thread |
| `@tool(min_scope="READ_ONLY")` | Measured in [tests/integration/test_stub_tools.py](tests/integration/test_stub_tools.py), then left out of the workflows on purpose: eight requests per turn |
| `openminion setup` presets (`cortensor-portal`, `groq`, `custom-openai-compatible`) and one `OPENMINION_HOME` per provider | [examples/long_brief/profiles.py](examples/long_brief/profiles.py) |
| `a2actl` | The canaries in [tests/canaries/](tests/canaries) |

## Use it

The smallest job, from [examples/quickstart.py](examples/quickstart.py): one agent turn, then one write that happens exactly once.

```python
from openminion import Agent
from outlast.workflow import Registry, step, workflow

registry = Registry()

@workflow("note.summarise", registry=registry)
class Summarise:
    @step(kind="model")   # tried again after a failure, with backoff, up to 60 times
    def draft(ctx):
        turn = ctx.agent_turn(
            # Outlast builds the OpenMinion runtime, one at a time, and passes it in.
            lambda runtime: Agent(instructions="Summarise the note in one short line.", runtime=runtime),
            ctx.input["text"],
            timeout_seconds=900,
        )
        return {"line": turn.text.removeprefix("openminion: ").strip()}

    @step                 # starts from the saved draft: a crash here never repeats the model turn
    def save(ctx):
        line = ctx.outputs["draft"]["line"]
        ctx.effect(       # applied exactly once: the row and its receipt commit together
            f"save:{ctx.job_key}",
            lambda conn: conn.execute("INSERT INTO notes VALUES (?, ?)", (ctx.job_key, line)),
        )
        return {"line": line}
```

`JobStore.accept(key, sender, method, input)` makes the job durable, and `Worker(store, registry).start()` runs it. Between two machines, `A2AWorkerEndpoint` serves the store over A2A and an `Outbox` with a `Deliverer` on the sending side keeps submitting and asking until it has a final answer. A step can also wait for a person with `ctx.wait_for_approval(...)`; the wait survives restarts.

## Farmhand

One staff message becomes one job with seven steps ([examples/farmhand/office.py](examples/farmhand/office.py)):

| Step | Kind | What it does |
| --- | --- | --- |
| `read` | model | An OpenMinion agent turns the message into typed events |
| `check` | code | Refuses a message with no farm event; lists every number and customer that is not in the message |
| `second_read` | model | An independent second reading by another agent; skipped after 8 failed tries |
| `compare` | code | The two readings, field by field |
| `anomaly` | code | Farm rules: many deaths, an unusual price, an unknown customer |
| `approve` | wait | Anything listed above goes to the owner; the job waits, across restarts, for as long as that takes |
| `commit` | effect | The ledger rows are written exactly once, marked `agree`, `single_read` or `owner_approved` |

A number reaches the ledger without the owner only when code found it in the message and, where there are two readings, both agree on what it means. When the second reading could not be had, the row is marked `single_read` (or the report goes to the owner, with `single_read="ask_owner"`). A report that leaves out a detail the ledger needs, such as the price of a sale, is refused with the reason after three readings. No model step can write. There are 30 synthetic fixture messages (14 English, 16 Pidgin). How the Portal's `oss-20b` read them is on [the live page](docs/results/live-portal.md), as far as that run got.

## Reproduce everything

| Command | What it shows | Needs | Time |
| --- | --- | --- | --- |
| `make demo` | The application end to end, with a kill in the middle | nothing | 30 s |
| `make test` | The fast tests | nothing | 2 min |
| `make test-all` | Every test that needs no key, with real processes and kills | nothing | 18 min |
| `make canaries` | The upstream findings still reproduce on the pinned OpenMinion | nothing | 4 min |
| `make brief-smoke` | Three briefs run three ways | nothing | 40 s |
| `make brief-offline` | The first table above, one seed of 40 briefs | nothing | 20 to 60 min |
| `make chaos-smoke`, `make chaos` | The second table above, small and full | nothing | 1 min, 85 min |
| `uv run python -m outlast report <store.db>` | A summary of a run: jobs by state, attempts and failure causes per step, agent turns that answered | a store file | seconds |
| [docs/runbooks/live.md](docs/runbooks/live.md) | The same against the Cortensor Portal (and Groq, on a plan larger than its free one) | keys | hours: the Portal's free plan allows 100 requests in two hours |

CI runs the lint, the fast tests and the demo on Linux for every push ([.github/workflows/ci.yml](.github/workflows/ci.yml)).

## Not done

- **Live numbers at scale.** Groq's free plan cannot run the measurement at all, and the Portal's allows 100 requests in two hours. The live runs are a handful of briefs and 30 farm messages, not hundreds, and there is no second provider to tell the network's part from the model's.
- **A chat front end.** The demo scripts the staff messages; there is no Telegram bot.
- **Two real machines.** The two services have run as two processes on one machine, over HTTP on 127.0.0.1.
- **Upstream.** The reports are drafts on disk.
- Current state and known limits: [STATUS.md](STATUS.md).

## Layout

```
outlast/               the library: store, workflow, worker, agent turns, A2A adapter, outbox, deliverer, report
outlast/chaos/         the benchmark; outlast/testing/ has the stand-in model and the process helpers
examples/quickstart.py the smallest job
examples/long_brief/   a five-turn agent measured three ways
examples/farmhand/     the application and its demo
tests/                 more than 600 tests; tests/canaries pin the upstream findings
docs/results/          the measurements and their data
docs/upstream/         the drafted reports and their reproductions
docs/decisions/        the decisions made while building, with what each costs if wrong
```

## Licence

MIT, see [LICENSE](LICENSE).

## Credits

The [demo video](https://youtu.be/M0lx5_K_IOs) is HTML rendered to video with HyperFrames. The voice is Kokoro, a text-to-speech model run on the laptop. The sounds are from Pixabay (Pixabay Content License), through the HyperFrames sound kit. There is no music. The film, like the rest of the project, was made with AI assistance. More in [docs/demo/README.md](docs/demo/README.md).
