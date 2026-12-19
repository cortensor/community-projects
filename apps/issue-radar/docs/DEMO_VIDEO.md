# The demo video

**https://check.amerb.com/issue-radar/demo.mp4** — 1 minute 32 seconds, 1280×720,
H.264, no audio track. Re-rendered 2026-12-19 (see "Which cut is this" below).

## What it shows

1. Title card (6 s).
2. One unedited `./scripts/demo.sh --limit 1` run captured on a Linux host, line by
   line with the second each line appeared. The free tier allows one reply every
   45 seconds, so the long model waits are compressed on playback and labelled
   `model turn in flight · free tier: one reply / 45 s`. Nothing else is altered.
   The run's own text includes the 413 the free tier returns when the post-turn
   self-check outgrows the 16,000-character cap — by then the decision is already
   stored, and the report says so.
3. The report that run wrote: `evidence/demo/triage-e7197432f859.md` — a real
   model decision (#922, P1, confidence 0.94) with a suggested reply.
4. The probe suite: the **2026-12-19 run on openminion 0.1.27**, exactly as
   `probes/run_probes.py` printed it (`evidence/probes/versions/0.1.27/probes.md`).
   Its own header line names the release and the date, and the window title repeats
   them, so the panel cannot be mistaken for the recording date. It reports three
   confirmed bugs (P04, P09, P10), three rough edges (P05, P07, P08) and four passes.
5. A closing card with the repository, the two notes (`docs/BUILDING_BLOCKS_TESTED.md`,
   `docs/WHAT_WE_LEARNED.md`), `pytest: 38 offline tests` and the probe count.

## Which cut is this

The first cut (2026-12-02) carried the probe output of that day — seven confirmed bugs,
and a closing card that said 18 tests, the suite size at the time. Nothing in the run
footage has changed since; on 2026-12-13 only the probe panel (0.1.26, 23 tests) and the
closing card were re-rendered, and on 2026-12-19 the same two panels were re-rendered
again from the 0.1.27 probe run and the 38-test suite, so the video and the repository
state the same numbers. The earlier cuts stay in this repository's git history and
beside the live file on the host as `demo-2026-12-02.mp4` and `demo-2026-12-13.mp4`.

## How it was produced

```bash
# on the host that ran the demo: prefix every line with its elapsed seconds
./scripts/demo.sh --limit 1 2>&1 | python3 -u tools/timestamp.py > run-timed.log

# render the captured text into frames and encode with ffmpeg
python3 tools/render_demo.py run-timed.log triage-e7197432f859.md probes.md demo.mp4 e7197432f859
```

`probes.md` on 2026-12-19 was the output of `PYTHONPATH=src:probes .venv/bin/python
probes/run_probes.py` on openminion 0.1.27 (committed as
`evidence/probes/versions/0.1.27/probes.md`).

`tools/timestamp.py` is four lines:

```python
import sys, time
t = time.time()
for line in iter(sys.stdin.readline, ""):
    sys.stdout.write("%7.1f| %s" % (time.time() - t, line))
```

The renderer (`tools/render_demo.py`) reads those timestamps, draws a terminal
window with Pillow, and pipes raw frames to `ffmpeg`. It compresses gaps of more
than six seconds to six seconds and prints the compression in the window title, so
the video never implies the model answered instantly.

## The v1.1 dashboard tour

`docs/img/dashboard-tour.mp4` — 13 s, 1280×800, a real Playwright screen capture of
`docs/index.html` (open decision #922, filter by approval status, scroll to the
proposal table with its Run column and the approval trail). It is the dashboard the
`make demo-gate` store renders, not the 2026-12-02 run footage.

## Evidence files

| File | What it is |
|---|---|
| `evidence/demo/run-timed.log` | the captured run, with the elapsed second of every line |
| `evidence/demo/triage-e7197432f859.md` | the report that run wrote |

The provider call log for the same setup is in `evidence/provider-calls.jsonl`
(earlier run) and `var/provider-calls.jsonl` when `make demo` is run locally.
