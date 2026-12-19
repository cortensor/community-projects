# Demo video

[outlast-demo.mp4](outlast-demo.mp4): 2 minutes 12 seconds, 1920×1080, narrated, with subtitles. On YouTube: https://youtu.be/M0lx5_K_IOs

Nothing in it is staged. The terminal scene shows lines copied from the output of one real run of `make demo`; some lines are left out to fit the frame, none is changed. Every number comes from a test, a recorded run or a published record.

## The narration, and where each claim comes from

| Line | Narration | Where it comes from |
| --- | --- | --- |
| 1 | On Cortensor's network, an answer can take minutes. Sometimes, it never comes. | Answers took 69 to 145 seconds in the pilot, and requests ended with HTTP 504 after about 437 seconds: [live-portal.md](../results/live-portal.md) |
| 2 | Last night, for almost an hour, not one request we sent was answered. | Every request sent between 01:05:27 and 01:59:43 UTC on 2026-12-19 failed; the next answer was to a request sent at 02:01:53. The relay records of [the brief run](../results/live-portal/briefs-oss-20b/relay.jsonl) and of [the `gemma4` run](../results/live-portal/brief-gemma4-2/relay.jsonl) |
| 3 | A plain agent script dies at its first failed request, and throws away every answer it already had. | Live, the plain script made 1 request and kept 0 turns: [results.jsonl](../results/live-portal/briefs-oss-20b/results.jsonl). Offline it finished 11 of 120: [long-brief-offline.md](../results/long-brief-offline.md) |
| 4, 5 | This is Outlast. Durable jobs for OpenMinion agents. Every agent turn becomes a checkpoint. A saved answer is never asked for again. | `make demo` counts it at the end of every run ("no model turn saved before the kill ran again"), and the live job's record shows no step started again after it was done: [events.jsonl](../results/live-portal/briefs-oss-20b/events.jsonl) |
| 6 to 10 | The demo: four reports in flight, the office process killed, a message delivered twice recorded once, a misread price caught and denied by the owner, seven of seven reports in the ledger. | One real run of `make demo`, on a stand-in model that fails half its requests on purpose. Run it: about 30 seconds, no key, no network |
| 11 | Offline, we ran the same five-turn job 120 times. As a plain script, 11 finished. As an Outlast job, all 120. | [long-brief-offline.md](../results/long-brief-offline.md) |
| 12 | 3,000 jobs, under kills, freezes and cut links. Every one recorded once. None twice. | [chaos-offline.md](../results/chaos-offline.md) |
| 13 | Live on Cortensor, one job kept its saved answers through the outage, a restart of its worker, and a laptop that slept for three and a half hours. Each time, it went on from where it stopped, and it finished the brief. The plain script made one request, and ended with nothing. | [live-portal.md](../results/live-portal.md), "Runs with the changed code"; [events.jsonl](../results/live-portal/briefs-oss-20b/events.jsonl), [steps.json](../results/live-portal/briefs-oss-20b/steps.json), [results.jsonl](../results/live-portal/briefs-oss-20b/results.jsonl) and [machine-sleep.json](../results/live-portal/machine-sleep.json) |
| 14 | Along the way, we found eight things to report in OpenMinion, each with a reproduction. | [UPSTREAM.md](../../UPSTREAM.md) and `docs/upstream/repro/` |
| 15 | Outlast. Clone it, and run make demo. Thirty seconds. No key. No network. | [README.md](../../README.md) |

## What it does not show

- The two tables in the fourth scene were measured offline, against a stand-in model. The film says so on screen.
- The live scene is one job on one model on one night. It is not a rate.
- The owner's two decisions in the demo are scripted, as they are in `make demo`.

## How it was made

HTML rendered to video with HyperFrames. The voice is Kokoro, a text-to-speech model run on the laptop. The sounds are from Pixabay (Pixabay Content License), through the HyperFrames sound kit. There is no music. The film was made with AI assistance, like the rest of the project.
