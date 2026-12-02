# FlakeScope report: order_agent.py

_deterministic probe only (--no-agent)_

- Runs: 8, median 16.1 s
- User-visible failures: 2/8 (runs [4, 7])
- Runs with internal symptoms: 2/8

## Symptoms

| Symptom | Runs | Known issue |
|---|---|---|
| `question_quote_on_new_task` | 2/8 [4, 7] | [927](https://github.com/openminion/openminion/issues/927) |
| `task_context_rejected` | 2/8 [4, 7] | [927](https://github.com/openminion/openminion/issues/927) |
| `task_update_refused` | 2/8 [4, 7] | [927](https://github.com/openminion/openminion/issues/927) |

## Runs

| Run | Exit | Seconds | Symptoms | Reply |
|---|---|---|---|---|
| 1 | 0 | 17.4 | — | openminion: Order A-104 is currently **ready** — it has cleared the current stage and is s |
| 2 | 0 | 16.1 | — | openminion: Order A-104 is **ready** — it's cleared for the next stage (pickup/dispatch). |
| 3 | 0 | 16.8 | — | openminion: Order A-104 status: **ready** — cleared for the next stage (pickup/dispatch). |
| 4 | 0 | 13.4 | question_quote_on_new_task, task_context_rejected, task_update_refused | openminion: I could not safely update the task conditions. Please restate the current task |
| 5 | 0 | 16.1 | — | openminion: Order **A-104** is currently **ready** — it's cleared for the next stage (pick |
| 6 | 0 | 14.6 | — | openminion: Order **A-104** is currently marked **ready** — it's cleared for the next stag |
| 7 | 0 | 12.6 | question_quote_on_new_task, task_context_rejected, task_update_refused | openminion: I could not safely update the task conditions. Please restate the current task |
| 8 | 0 | 18.7 | — | openminion: Order **A-104** status: **ready** — cleared for the next stage (pickup/dispatc |
