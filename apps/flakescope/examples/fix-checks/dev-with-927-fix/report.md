# FlakeScope report: order_agent.py

_deterministic probe only (--no-agent)_

- Runs: 8, median 16.3 s
- User-visible failures: 0/8
- Runs with internal symptoms: 8/8

## Symptoms

| Symptom | Runs | Known issue |
|---|---|---|
| `closure_call_untracked` | 8/8 [1, 2, 3, 4, 5, 6, 7, 8] | [926](https://github.com/openminion/openminion/issues/926) |

## Runs

| Run | Exit | Seconds | Symptoms | Reply |
|---|---|---|---|---|
| 1 | 0 | 16.5 | closure_call_untracked | openminion: Order **A-104** is currently marked **ready** — that's the live status from th |
| 2 | 0 | 16.3 | closure_call_untracked | openminion: Order **A-104** is currently marked **ready** — it's cleared to move on to the |
| 3 | 0 | 14.8 | closure_call_untracked | openminion: Order **A-104** status: **ready** — it has cleared the current stage and is se |
| 4 | 0 | 15.7 | closure_call_untracked | openminion: Order **A-104** is currently marked **ready** — the live order lookup confirms |
| 5 | 0 | 17.2 | closure_call_untracked | openminion: Order **A-104** is currently marked **ready** in the order system. |
| 6 | 0 | 16.2 | closure_call_untracked | openminion: Order **A-104** is currently marked **ready** — pulled live from the order sys |
| 7 | 0 | 14.7 | closure_call_untracked | openminion: Order **A-104** is currently marked **ready** — cleared for the next stage (pi |
| 8 | 0 | 17.5 | closure_call_untracked | openminion: Order **A-104** status: **ready** — cleared for the next stage (pickup or disp |
