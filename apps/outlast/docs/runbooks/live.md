# Live runs: Groq and Cortensor Portal

Everything in this repository runs offline with no keys. This page is for the runs that need a real provider. A provider that has been run has a results page, listed in the [README](../../README.md); nothing in the repository stands in for a run that was not made.

## Keys

- Cortensor Portal: sign up at https://portal.cortensor.network and use "Create API key" in the Portal. The secret is shown once. The plan is free.
- Groq: https://console.groq.com/keys. On Groq's free plan this measurement cannot run: see [Groq](#groq-on-its-free-plan).

```bash
cp .env.example .env        # .env is in .gitignore; never commit it
# fill in CORTENSOR_API_KEY and GROQ_API_KEY
set -a; . ./.env; set +a    # load them into this shell only
```

Each provider gets its own OpenMinion home inside the run folder. Your own OpenMinion configuration is never read or changed. OpenMinion reads the key from the environment; setup and a turn that answers do not write it to disk. One case can: if a provider repeats the key in an error message, OpenMinion keeps that message in its state files in the run's home (`state/openminion.db`, `state/brain/sessions.db`). Outlast's own files are cleaned of it. Treat a run folder that has seen authentication errors as holding the key, and do not share its `home/`.

| Profile | Preset | Model | Key | Longest turn |
| --- | --- | --- | --- | ---: |
| `groq` | `groq` | `openai/gpt-oss-20b` | `GROQ_API_KEY` | 180 s |
| `portal` | `cortensor-portal` | `oss-20b` | `CORTENSOR_API_KEY` | 900 s |
| `portal-gemma4` | `cortensor-portal` | `gemma4` | `CORTENSOR_API_KEY` | 900 s |

Groq serves the same open weights as the Portal's `oss-20b`. It was meant as the control: what Groq gets right and the Portal does not is the network, not the model.

## The Portal's request allowance

The Portal's free plan allows **100 requests in any 2 hours and 1,000 in any 7 days**. Requests that fail count; a request refused for the allowance (HTTP 429) does not. These numbers and rules are in the text of the Portal's own web app (its usage and plan pages, read 2026-12-19); the documentation pages we read do not give them.

A run that meets the allowance measures the allowance, not the network. So the two commands below pace themselves to it:

- Every model request is noted in a record, `runs/quota/api.cortensor.app.log`, which every run from this folder shares (`--quota-dir` puts it elsewhere). A run keeps to 95 requests in any 2 hours and 950 in any 7 days.
- Before a plain-script brief and before every turn attempt of a job, the run waits until the requests fit. The report says how long it waited and leaves that waiting out of its times.
- If the provider refuses a request with 429 all the same, every run holds for as long as the reply's `Retry-After` says (ten minutes when it names no time). A plain-script brief that met such a refusal is left out of the report's table, and the report says so.
- When there is no room for more than three hours (the weekly allowance is used up), the command stops with exit code 3. The same command typed again later goes on from there.

One turn is two requests here, so the allowance is about 47 turn attempts in 2 hours. Plan a run in hours.

A request the network cannot serve comes back after about 437 seconds as HTTP 504 with `"code":"router_timeout"`, and it counts against the allowance too. The Portal's own status is public and needs no key: `https://api.cortensor.app/public/stats/summary?range=24h` (`status`, and requests and latency per quarter hour). Look at it before a run and keep a copy beside the results.

## Groq, on its free plan

It cannot run this. Groq refused every answer request as too large (HTTP 413): OpenMinion sends about 45,000 bytes for a turn, which is more than the free plan's 8,000 tokens a minute. Record and reasons: [docs/results/live-groq.md](../results/live-groq.md). With a larger allowance the commands below are unchanged; that has not been tried.

## 1. Does the provider answer? (one request, seconds)

```bash
uv run python -m examples.long_brief --provider groq --preflight
uv run python -m examples.long_brief --provider portal --preflight
uv run python -m examples.long_brief --provider portal-gemma4 --preflight
```

Exit 0 and `preflight: <model> is offered` means the key works and the model is there. Exit 2 names what is wrong: the key variable that is missing, or the models the provider does offer.

## 2. The five-turn brief, as a plain script and as an Outlast job

```bash
uv run python -m examples.long_brief --provider portal --runs 6 --out runs/long_brief/portal
uv run python -m examples.long_brief --provider portal-gemma4 --runs 4 --out runs/long_brief/portal-gemma4
uv run python -m examples.long_brief --provider groq --runs 20 --out runs/long_brief/groq   # needs more than Groq's free plan
```

`--runs` is sized to the allowance. Leave `--budget`, the number of times a turn of the job may be tried, at the library's default of 60. We began with `--budget 12` to save requests, and in the Portal's outage of 2026-12-19 that limit would have ended the job while the Portal was still down ([the page](../results/live-portal.md) says how the run was continued).

- Keep the machine on mains power and awake for the whole run. Ours ran its battery out and slept for three and a half hours in the middle of one; on macOS `caffeinate -i` prevents idle sleep, not the sleep an empty battery forces. The job goes on from its saved turns after the wake, but the time is lost and requests in flight fail.

- Live, two ways are run by default: `one_shot` (five turns in a row, the first failure ends it) and `durable` (the same five turns as an Outlast job). Add `--modes one_shot,restart,durable` to also run the restart loop; on a failing provider it makes many requests.
- Every model request goes through a local counting relay, so the report's request counts, failure causes and request times are what was on the wire.
- A run can be stopped with Ctrl-C and continued: the commands above name their folder with `--out`, so the same command typed again carries on where it stopped. (Without `--out` every run gets a new folder named after the time, and the stop message says which `--out` to add.) A run folder refuses to continue under different settings.
- Requests: a brief is five turns of two requests each on the lean profile, so a brief that finishes costs at least 10 requests, plus two for every turn that is tried again. An answer request to the Portal took 69 to 145 seconds in the pilot, and four to five minutes when it was answered at all during the disruption of 2026-12-19.
- Output: `report.md` and `report.json` in the run folder. `runs/` is not committed. To publish a result, copy `report.md` to `docs/results/long-brief-<provider>.md` and `report.json` beside it.

## 3. Reading accuracy on the 30 farm messages

```bash
uv run python -m examples.farmhand accuracy --provider portal --out runs/accuracy/portal
uv run python -m examples.farmhand accuracy --provider groq --out runs/accuracy/groq   # needs more than Groq's free plan
```

Each reading is saved to `rows.jsonl` in the folder as it is made. The same command with the same `--out` carries on with the messages that are left, and reads again the ones that got no answer, so run it once more after an outage. `--tries` sets how often a message is tried in one run (4 unless given).

One reading of each fixture message by the first reader. A turn that fails is tried again, up to four times with five seconds between, so the table measures the reader and not the provider's failures; it says how many messages needed more than one try. The table says how many were read exactly, how many differently, and of those how many code alone would have stopped. Thirty turns per provider, plus the tries that failed.

## 4. The office service against a real model

```bash
export OUTLAST_A2A_TOKEN="$(python -c 'import secrets; print(secrets.token_hex(24))')"
uv run python -m examples.farmhand office --dir runs/office --provider portal --port 18790
```

`--provider` builds an OpenMinion home for that provider under `runs/office/home`. The office listens on 127.0.0.1 only and refuses to start without a token. A sender reaches it with `outlast.a2a_adapter.A2AClient` and an `outlast.outbox.Outbox`, as [examples/farmhand/demo.py](../../examples/farmhand/demo.py) does. The Telegram bots and the two-machine deployment of the design (sections 8.2, 8.4 and M6 to M8) are not built: see [STATUS.md](../../STATUS.md).

## Disk

OpenMinion 0.1.27 leaves two database snapshots in its home at every agent's first run (139 KB together, upstream issue #1125) and its `telemetry.db` grows with every turn. Here a home grew by about 380 KB per agent turn: over 1 GB after 2,847 turns. Outlast does not delete OpenMinion's files. To remove snapshots older than a week from a home:

```bash
find runs/office/home/.openminion -path '*.bak/*.sqlite' -mtime +7 -delete
```

## What to check before quoting a number

- The report's first lines say which provider, model, preset and settings produced it. Quote them with the number.
- A live run measures one provider on one day. The Portal's own hourly failure share ranged from under 5% to over 70% in the week of public statistics kept in `research/`.
