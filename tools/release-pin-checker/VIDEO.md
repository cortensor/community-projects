# Demo video (Cortensor Hackathon #5)

`video/release-pin-checker-demo.mp4`: 2 min 46 s, 1920x1080, 30 fps, no audio, on-screen captions only.

It is rendered by [`video/render_demo.py`](video/render_demo.py) from the files of the real runs on 17 Dec 2026, not
from a screen capture: the stdout transcripts in `runs/run1.txt`, `runs/run1-retry.txt`, `runs/run2.txt`, the
OpenMinion session events of the same runs (`runs/run*-timeline.txt`, read from the local session store by
`timeline.py`) and the two reports. Each run scene shows the terminal on the left and the session events on the right
at their recorded offsets; the replay speed (x2 or x3) and the real elapsed seconds are on screen. Every frame says
that it is rendered from the real run output. No voice, generated or recorded.

To rebuild it (Pillow and ffmpeg needed):

```bash
python video/render_demo.py <empty frames folder> video/release-pin-checker-demo.mp4
```

## Scenes

| Time | Scene |
|---|---|
| 0:00-0:09 | Title: the question the agent answers |
| 0:09-0:22 | How it works: two READ_ONLY tools, code owns the facts |
| 0:22-0:57 | Run 1, `gonka-ai/gonka@aa3c763`: both tools succeed, then OpenMinion's closure judge fails (openminion#1119); the agent reports it and exits 1 |
| 0:57-1:26 | Re-run in the same durable session: verified turn; the model's summary says 3 unchecked downloads, the report says 4 |
| 1:26-1:39 | Report 1: FAIL, the Darwin archive unpinned, four Makefile downloads unchecked, the fix the model missed added by the checker |
| 1:39-2:01 | Run 2, head of the fix PR gonka-ai/gonka#2291 on `CosmWasm/wasmvm v2.2.11`: PASS |
| 2:01-2:10 | Report 2: unused release assets marked "not used here" |
| 2:10-2:24 | openminion#797: our report, LBCron's fix (#801), the 0.1.27 re-test |
| 2:24-2:38 | What we learned |
| 2:38-2:46 | Try it |
