# Status: Cortensor Night Shift

**Updated:** 2026-12-11

## Current Status
- Running: a PyClaw (`openminion==0.1.25`) monitor, reporter, verifier subagent and node-watch bot on a Debian 12 `e2-micro` VM (1 GB), unattended since 3 Dec 2026, one checked report every morning to https://t.me/cortensor_night_shift. Live figures: https://bck-stack.github.io/night-shift/status/
- 7-day run (3 Dec 08:02 to 10 Dec 08:02 UTC): 4,055 collections OK and 1 failed; 7 of 7 morning reports delivered, every posted number taken from the store; 0 crash restarts, 1 in-loop recovery; peak memory 199 MB of a 700 MB cap. Details: `docs/FIELD-REPORT.md`, section "The 7-day run".
- Cortensor Portal: 38 requests from 5 to 10 Dec (a daily probe of the four models plus the morning report prompt run side by side on `oss-20b`); the side-by-side turn first returned on 10 Dec, in 249.7 s, with the correct numbers.
- Tests: 214 (`pytest -v`, no keys needed), CI on every push.
- Demo video: https://youtu.be/7s4f-yDdH44

## Known Issues
- Portal drafts are measured, not posted: response times (up to 249.7 s) do not fit the report turn, so OpenRouter drafts the posted report and Portal runs beside it.
- `/watch` and `/status` are answered on the next 15-minute collection round, not instantly.
- Upstream: `memctl consolidate` asks for a model key with nothing to do (openminion#969, fix PR #982 in review).

## Roadmap
- Move the posted draft to Portal once a Portal turn fits the report window.
- Answer bot commands between collection rounds.
