# SimFix Minion demo video: timeline for the editor

**Goal:** one MP4, 1920x1080, about 3 minutes (contest limit 1 to 5 minutes), English AI voiceover,
English subtitles (burned in or as a separate .srt), no face, no human voice.
**Contest rule (DoraHacks Cortensor Hackathon #5, read 12/12):** "Include a 1–5 minute video showing the
agent running and its result" and the entry must "show a real model-backed run". Nothing about camera,
voice or language. "AI-assisted development is allowed."

**Files in this folder**
- `slides/*.png`: title, the loop, SDK findings, end card (1920x1080). `04_PLACEHOLDER_real_run.png` is a
  stand-in only and must not appear in the final video.
- `clips/*.mp4`: silent 1920x1080 terminal recordings of real commands (30 fps). Each ends with a 3 s hold;
  long waits are already shortened. `stills/*.png` are their last frames, for holding longer.
- `raw/*`: the `script` recordings the clips were rendered from (typescript + timing).
- `narration.md`: the voiceover text, scene by scene. `subtitles.srt`: the same lines with rough timings;
  re-time them to the final voiceover.
- `tools/`: scripts that produced all of the above (`make_clips.sh`, `make_slides.py`, `make_script.py`).

**Real vs keyless footage.** The keyless clips use the project's scripted mock model, and the terminal says
so on screen ("[mock] scripted stand-in model ... not an AI"). That is fine for S6 (decline path), S8 (tests)
and S8b (`simfix new`). **S5 must be the real model run** (`clips/04_real_run.mp4`), which needs Ivan's own free API key
and is recorded on his machine. Until it exists, cut S5 with `clips/04m_mock_run.mp4` for timing only and
swap it before export. `04m_mock_run.mp4` has the same layout as the real one will have.

**Style.** Dark terminal background (#12141A). Subtitles: white, bottom centre, no background box needed
except over the terminal text (use a semi-transparent dark box there). Optional subtle background music at
low volume; no music is required. No transitions beyond short crossfades.

## Timeline
| Time (approx.) | Scene | Asset | What to do |
|---|---|---|---|
| 00:00:00 to 00:00:14 | S1 Title | `slides/01_title.png` | Hold the slide for the whole scene. Soft fade in. |
| 00:00:14 to 00:00:36 | S2 The loop | `slides/01b_loop.png` | Hold. Optional: reveal the six steps one by one in time with the words. |
| 00:00:36 to 00:00:54 | S3 Six bugs | `clips/02_tasks.mp4 (still: stills/02_tasks.png)` | Play the clip, then hold its last frame until the lines end. |
| 00:00:54 to 00:01:06 | S4 Task gray_code | `clips/03_spec.mp4 then clips/03b_dut.mp4` | Play both clips back to back; hold the dut.v frame. Optional zoom on the `<<` in dut.v. |
| 00:01:06 to 00:01:43 | S5 Real model run | `clips/04_real_run.mp4 (NOT YET RECORDED; stand-in for timing only: clips/04m_mock_run.mp4 or slides/04_PLACEHOLDER_real_run.png)` | The heart of the video and what the rules require ("a real model-backed run"). Use ONLY the real clip in the final cut. Slow down or hold around the `approve? [y/N] y` line; optional highlight box on it and on the final `outcome:` line. |
| 00:01:43 to 00:01:57 | S6 Decline path | `clips/05_decline.mp4` | Play; hold on the `outcome: declined` line, then on the unchanged dut.v. |
| 00:01:57 to 00:02:27 | S7 SDK findings | `slides/06_findings.png` | Hold. Optional: highlight F2 (yellow) while it is spoken. |
| 00:02:27 to 00:02:38 | S8 Keyless tests | `clips/07_pytest.mp4 (re-record on WSL so it shows 35 passed; the cloud clip shows 34)` | Play; the dots run, then hold on `35 passed`. |
| 00:02:38 to 00:02:48 | S8b Your own design (optional) | `clips/07b_new.mp4` | Optional scene; cut it if the video runs long. Hold on the `baseline: fail` and `next:` lines. |
| 00:02:48 to 00:03:08 | S9 End card | `slides/08_end.png (replace <REPO_URL> with the real link, or drop that line)` | Hold 3 s after the last word, fade out. |

## Before export
1. S5 uses `clips/04_real_run.mp4`, not the mock clip or the placeholder slide.
2. The S5 result subtitle matches the clip (see `narration.md`).
3. `08_end.png` shows the real repo link, or that line is removed.
4. S8 shows `35 passed` (the clip re-recorded on WSL), matching the narration.
5. Length between 1:00 and 5:00. Upload is unlisted (a Muse/Ivan step, not the editor's).
