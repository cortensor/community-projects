# Night Shift on one page: each judging criterion and where to check it

Live figures change every 15 minutes, so this page links to them instead of copying them: the
[status page](https://bck-stack.github.io/night-shift/status/) (and its
[`status.json`](https://bck-stack.github.io/night-shift/status/status.json)) and the
[Telegram channel](https://t.me/s/cortensor_night_shift). The 2-minute demo video: https://youtu.be/7s4f-yDdH44.

## Try it in 3 minutes

| Minute | Do this | You should see |
|---|---|---|
| 0–1 | Open https://t.me/s/cortensor_night_shift | One report every morning since 3 Dec 2026, posted by the VM without anyone touching it, and a chart card under the report from 5 Dec |
| 1–2 | Open https://bck-stack.github.io/night-shift/status/ | The green banner (time up, collection cycles, crash restarts, last collection), 7-day charts, the daily Portal probe per model, and the field log of what broke and how it was fixed |
| 2–3 | `git clone https://github.com/bck-stack/night-shift && cd night-shift`, then `uv run --python 3.12 night-shift collect` and `uv run night-shift report --no-telegram --no-model` | One live collection from the Cortensor explorer, dashboard and Portal, then a report in which every number matches the stored readings. No API key and no `.env` needed; 41 s on a fresh clone with uv's cache warm |

Node operators can send `/watch <node address>` to [@Night_Shift_2026_bot](https://t.me/Night_Shift_2026_bot) in a private chat, and anyone can ask it a question about the stored data with `/ask <question>` (for example `/ask Which Portal models have been failing this week?`). Commands are read every 10 seconds; an `/ask` answer takes 4.5 to 9 s more and consists of stored records only.

## Screening checks (Cortensor DevLog, 5 Dec 2026)

| Check | Evidence |
|---|---|
| Source code | This repository, MIT. `src/night_shift/` (collectors, agent, grounding, incidents, supervisor, status page, Portal probe), `tests/` (253 tests, offline) |
| Meaningful PyClaw / OpenMinion use | `Agent` + `APIRuntime` write and verify the report ([`agent.py`](../src/night_shift/agent.py)); `@tool(dangerous=True)` + `approval_callback` with a UTC expiry gate incident notes and `Handoff` sends anomalies to an `investigator` ([`incidents.py`](../src/night_shift/incidents.py)); `MemoryService` keeps one fact per report in `agent:night-shift`; `memctl consolidate` daily and `openminion doctor --json` hourly; session timelines and durable approvals feed the status page |
| Real model runs | The morning report is written by a model (OpenRouter, Gemini 2.5 Flash-Lite) and audited by a verifier subagent; the model's text is posted when it passes the grounding scan, the line check, the layout check and the verifier, otherwise the deterministic report built from the same stored numbers goes out with the reason recorded. What went out on each day of the run, and why, is in the field report (item 20); since 4 Dec 23:11 UTC the same prompt also runs on Cortensor Portal side by side (`gemma4` from 4 to 8 Dec, `oss-20b` from 8 Dec 19:39 UTC onwards, after the Telegram send); a daily probe sends one request to each Portal model (`gemma4`, `oss-20b`, `oss-120b`, `qwen`). Logged per run in `runs/<date>/events.jsonl` on the VM and summarised on the status page |
| Reproducibility | `pytest` (no keys, about 2 minutes); `night-shift replay runs/sample-soak` replays a recorded run; [`deploy/setup-vm.sh`](../deploy/setup-vm.sh) and the systemd units rebuild the VM setup |
| More than a wrapper or scripted demo | Unattended 7-day run on a 1 GB VM (3 to 10 Dec 2026: 4,055 of 4,056 collections OK, 7/7 morning reports, 0 crash restarts; [numbers](FIELD-REPORT.md#the-7-day-run-3-dec-0802--10-dec-0802-utc)), still running, with daily reports, systemd restart protection, hourly status publishing, and a field log of real failures fixed during the run |

## Judging criteria

| Criterion (weight) | What Night Shift shows | Where |
|---|---|---|
| Working functionality and useful outcome (25%) | A monitor that has run on its own since 3 Dec: 15-minute collection from the explorer, dashboard and Portal; a morning report with no unverified number; per-node `/watch` alerts for operators; `/ask` answered from stored records; a public status page | [Channel](https://t.me/s/cortensor_night_shift), [status page](https://bck-stack.github.io/night-shift/status/) |
| Meaningful OpenMinion SDK usage (20%) | Agent turns only where a model helps (report, verification, anomaly triage); tools with approval gates; delegation; memory; maintenance and diagnostics on a schedule | [README: OpenMinion SDK Workflow](../README.md#openminion-sdk-workflow), [Building Blocks Tested](FIELD-REPORT.md#building-blocks-tested) |
| Reproducibility and demo quality (20%) | Offline test suite with recorded real fixtures; replayable sample run; a 3-minute live path that needs no key; [demo video](https://youtu.be/7s4f-yDdH44) | Section above, [README: How to Test](../README.md#how-to-test-in-a-few-minutes) |
| Building-block findings and improvement feedback (25%) | Two OpenMinion bugs filed, confirmed by a maintainer, with fix PRs; differences between 0.1.24, 0.1.25 and 0.1.26; product feedback ranked by usefulness; 24 of the field report's 31 numbered items are faults in our own code, each fixed with a test (the other seven are OpenMinion findings, the Portal measurement, the 0.1.27 check and the day-by-day summary) | [FIELD-REPORT.md](FIELD-REPORT.md), [field log](https://bck-stack.github.io/night-shift/status/#field-log) |
| Relevance to Cortensor builder workflows (10%) | Watches the Cortensor network itself; measures Portal models every day; gives node operators `/watch`; reports explorer and dashboard slow spells with numbers | [Portal health](https://bck-stack.github.io/night-shift/status/#portal-health), [SOURCES.md](SOURCES.md) |

## Bonus consideration

| Item | Evidence |
|---|---|
| Bug reports with fix PRs | `memctl consolidate` needed a model key with nothing to do: [issue #969](https://github.com/openminion/openminion/issues/969), [PR #982](https://github.com/openminion/openminion/pull/982). `--demo` help described behaviour `run` does not have: [issue #968](https://github.com/openminion/openminion/issues/968), [PR #983](https://github.com/openminion/openminion/pull/983), merged on 10 Dec 2026 and released in openminion 0.1.26 the same day |
| Portal testing | Side by side on every morning report since 4 Dec 23:11 UTC (the full OpenMinion turn on `gemma4` timed out at 120 s on each of 5 to 8 Dec, recorded as `portal_compare` in the run log; since 8 Dec 19:39 UTC the turn uses `oss-20b` and runs after the report is sent), plus a daily probe of all four Portal models with latency, timeouts and grounding |
| Tests and documentation | 253 offline tests; field report with the exact headings "Building Blocks Tested" and "What We Learned" |
