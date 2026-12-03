# Demo video

`docs/demo.mp4`: 3 minutes 20 seconds, 1280x720, no sound, captions on screen.

The video is not a screen recording. `demo/make_video.py` renders it from `demo/transcript.txt`, the terminal session recorded on 2026-12-03 at 21:02-21:14 JST with `gemini-3.1-flash-lite` (free tier). Commands are typed out, the recorded output follows, and the time each command took is shown as `[wait cut: the command took N s]`. The one scene that is not from the transcript is the test run: the script runs `pytest` while rendering and shows that output (`31 passed`; the transcript has 30 because one rule was added after the recording).

| # | Starts at | On screen | Caption |
|---|---|---|---|
| 1 | 0:00 | Title card, then what the tool does. | Cortensor Hackathon #5 asks builders to test OpenMinion and report what breaks. repro-check reads a draft bug report before it is filed. |
| 2 | 0:16 | `type samples\report2.md`, then `python repro_check.py samples/report2.md`: `likely_duplicate`, #719. | This draft is a real bug I hit on the first day. The agent found #719, which describes the same failure. I did not file it; I added a comment on #719. |
| 3 | 0:47 | `python repro/provider_503.py 503`: `provider requests: 9`. Then `python repro_check.py samples/report3.md`: `likely_duplicate`, #717 and #759. | Nine requests in under four seconds on 503. I had searched by hand twice and found no report. The agent's keywords matched two issues; the tool added any-keyword matches, and two of those already describe the retry schedule. The model said `ready`; the application changed the verdict. |
| 4 | 1:27 | `python repro/setup_config_path.py`, then `python repro_check.py samples/report4.md`: `ready`. | `setup --no-chat` writes the config into the current directory; the documentation names the home directory. Five passages, one search, no duplicate. Filed as openminion issue #976. |
| 5 | 1:53 | `type samples\report5.md`, then `python repro_check.py samples/report5.md`: `needs_work`. | The same finding written carelessly. The model offered an "expected" sentence that is not in the draft, so the application counted it as NO. On this small model the same draft was wrongly judged `ready` in two of four runs. |
| 6 | 2:20 | `repro_check.py`: the `Agent(...)` call, `verify_quotes`, `settle`. | One turn, one OpenMinion `Agent`, two tools, the first call forced to be the search. The application checks every passage and owns the final verdict. |
| 7 | 2:50 | `python -m pytest tests -q`: `31 passed`. | Thirty-one tests for the application's rules. No model, no network. |
| 8 | 2:58 | README "What I learned", eight headings. End card with the repository URL. | Eight things I learned about the SDK, each with a script or a recorded run behind it. |

## Notes

- Scene 5 shows a correct verdict. On `gemini-3.1-flash-lite` the same draft came out `ready` in 2 of 4 runs (`FINDINGS.md`, 20:21 and 21:00); the caption says so.
- The video shows no key, no environment variable and no local path. The transcript writes the working directory as `<cwd>`.
