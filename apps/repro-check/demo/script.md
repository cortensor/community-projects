# Demo video

`docs/demo.mp4`: 3 minutes 20 seconds, 1280x720, no sound, captions on screen.

The video is not a screen recording. `demo/make_video.py` renders it from `demo/transcript.txt`, the terminal session recorded on 2026-12-03 at 21:02-21:14 JST with `gemini-3.1-flash-lite` (free tier). Commands are typed out, the recorded output follows, and the time each command took is shown as `[wait cut: the command took N s]`. Three things are not from the transcript: the two drafts shown with `type`, the code in scene 6 and the headings in scene 8 are read from the repository when the video is rendered, and the test run is made at that moment: the script runs `pytest` while rendering and shows that output (`45 passed`; the transcript has 30 because 15 tests were added after the recording).

| # | Starts at | On screen | Caption |
|---|---|---|---|
| 1 | 0:00 | Title card, then what the tool does. | Cortensor Hackathon #5 asks builders to test OpenMinion and report what breaks. repro-check reads a draft bug report before it is filed. |
| 2 | 0:16 | `type samples\report2.md`, then `python repro_check.py samples/report2.md`: `likely_duplicate`, #719. | This draft is a real bug I hit on the first day. The agent found #719, which describes the same failure. I did not file it; I added a comment on #719. |
| 3 | 0:46 | `python repro/provider_503.py 503`: `provider requests: 9`. Then `python repro_check.py samples/report3.md`: `likely_duplicate`, #717 and #759. | Nine requests in under four seconds on 503. I had searched by hand twice, seen #717, judged it different, and missed #759. The agent's keywords matched two issues; the tool added any-keyword matches, and two of those already describe the retry schedule. The model said `ready`; the application changed the verdict. |
| 4 | 1:22 | `python repro/setup_config_path.py`, then `python repro_check.py samples/report4.md`: `ready`. | `setup --no-chat` writes the config into the current directory; the documentation names the home directory. Five passages, one search, no duplicate. Filed as openminion issue #976. |
| 5 | 1:47 | `type samples\report5.md`, then `python repro_check.py samples/report5.md`: `needs_work`. | The same finding written carelessly. The model offered an "expected" sentence that is not in the draft, so the application counted it as NO. On this small model the same draft was wrongly judged `ready` in two of four runs. |
| 6 | 2:17 | `repro_check.py`: the `Agent(...)` call, `verify_quotes`, `settle`. | One turn, one OpenMinion `Agent`, two tools, the first call forced to be the search. The application checks every passage and owns the final verdict. |
| 7 | 2:45 | `python -m pytest tests -q`: `45 passed`. | 45 tests for the application's rules. No model, no network. |
| 8 | 2:52 | README "What I learned", eight headings. End card with the repository URL. | Eight things I learned about the SDK, each with a script or a recorded run behind it. |

## Notes

- Captions also state facts that the terminal output on screen does not show: the comments on #719 and #759, issue #976, "the model itself said ready" (`model_verdict` in `runs/20261203-210812-report3.json`), what the getting-started document says, and "two of four runs" (`FINDINGS.md`). The top bar's "Real terminal output, replayed" refers to the terminal text, not to the captions.
- Scene 5 shows a correct verdict. On `gemini-3.1-flash-lite` the same draft came out `ready` in 2 of 4 runs (`FINDINGS.md`, 20:21 and 21:00); the caption says so.
- The video shows no key, no environment variable and no local path. The transcript writes the working directory as `<cwd>`.
