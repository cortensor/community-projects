# The demo video

**https://check.amerb.com/issue-radar/demo.mp4** — 1 minute 32 seconds, 1280×720,
H.264, no audio track.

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
4. The probe suite output: 10 probes — seven confirmed-bug verdicts covering six
   distinct defects on `openminion==0.1.24`.
5. A closing card with the repository link.

## How it was produced

```bash
# on the host that ran the demo: prefix every line with its elapsed seconds
./scripts/demo.sh --limit 1 2>&1 | python3 -u tools/timestamp.py > run-timed.log

# render the captured text into frames and encode with ffmpeg
python3 tools/render_demo.py run-timed.log triage-e7197432f859.md probes.txt demo.mp4 e7197432f859
```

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

## Evidence files

| File | What it is |
|---|---|
| `evidence/demo/run-timed.log` | the captured run, with the elapsed second of every line |
| `evidence/demo/triage-e7197432f859.md` | the report that run wrote |

The provider call log for the same setup is in `evidence/provider-calls.jsonl`
(earlier run) and `var/provider-calls.jsonl` when `make demo` is run locally.
