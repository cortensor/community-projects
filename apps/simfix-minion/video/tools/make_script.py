"""Writes the narration script, the English subtitles (.srt) and the timeline from one table.

    python3 make_script.py   # writes ../narration.md, ../subtitles.srt, ../timeline.md

Timings assume about 2.4 spoken words per second plus a short gap; the editor should re-time the
subtitles to the final voiceover (the text stays the same).
"""
import os, re

V = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
WPS, GAP = 2.4, 0.6

# (scene id, visual asset(s), what the editor does with it, [narration lines (one subtitle each)])
SCENES = [
 ("S1 Title", "slides/01_title.png", "Hold the slide for the whole scene. Soft fade in.",
  ["This is SimFix Minion, an agent built on the OpenMinion 0.1 Python SDK.",
   "It fixes failing Verilog designs, and it never edits a file without a human's approval."]),
 ("S2 The loop", "slides/01b_loop.png", "Hold. Optional: reveal the six steps one by one in time with the words.",
  ["The loop is simple. Run the testbench, read the spec and the RTL, and propose the smallest patch.",
   "OpenMinion holds that patch until a human approves it.",
   "Then the agent re-simulates, a reviewer agent checks the diff, and the harness re-runs the simulation itself."]),
 ("S3 Six bugs", "clips/02_tasks.mp4 (still: stills/02_tasks.png)", "Play the clip, then hold its last frame until the lines end.",
  ["It ships with six small hardware designs. Each has a self-checking testbench, and each one currently fails.",
   "A shift in the wrong direction, a counter that wraps at the wrong value, a missing overflow clamp, and so on."]),
 ("S4 Task gray_code", "clips/03_spec.mp4 then clips/03b_dut.mp4", "Play both clips back to back; hold the dut.v frame. Optional zoom on the `<<` in dut.v.",
  ["Take gray_code. The spec says gray equals bin XOR bin shifted right by one.",
   "The design shifts left instead, so the testbench fails."]),
 ("S5 Real model run", "clips/04_real_run.mp4 (NOT YET RECORDED; stand-in for timing only: clips/04m_mock_run.mp4 or slides/04_PLACEHOLDER_real_run.png)",
  "The heart of the video and what the rules require (\"a real model-backed run\"). Use ONLY the real clip in the final cut. Slow down or hold around the `approve? [y/N] y` line; optional highlight box on it and on the final `outcome:` line.",
  ["Now a real run with a real language model.",
   "The agent runs the testbench and sees the failures. Then it reads the spec and the RTL, and proposes a small patch.",
   "OpenMinion's action policy stops the write and asks first. Here the answer is yes.",
   "The agent re-runs the simulation, and an independent reviewer agent checks the change.",
   "Finally the harness re-runs the simulation on its own. [RESULT_LINE]"]),
 ("S6 Decline path", "clips/05_decline.mp4", "Play; hold on the `outcome: declined` line, then on the unchanged dut.v.",
  ["Here is the other path. On onehot_check, the answer is no.",
   "OpenMinion ends the turn, the design file is left untouched, and the harness confirms it still fails."]),
 ("S7 SDK findings", "slides/06_findings.png", "Hold. Optional: highlight F2 (yellow) while it is spoken.",
  ["While building this, thirteen probes of the SDK produced ten findings.",
   "For example, the output schema is never sent to the model, and a denied approval ends the whole turn.",
   "One is a real bug not yet reported upstream: the repeat-call guard is reset only by built-in file tools, so the agent never sees its own successful fix. We traced it to the source."]),
 ("S8 Keyless tests", "clips/07_pytest.mp4 (re-record on WSL so it shows 35 passed; the cloud clip shows 34)", "Play; the dots run, then hold on `35 passed`.",
  ["Everything is reproducible without a key. Thirty-five tests, including end-to-end runs through the real OpenMinion runtime with a scripted endpoint."]),
 ("S8b Your own design (optional)", "clips/07b_new.mp4", "Optional scene; cut it if the video runs long. Hold on the `baseline: fail` and `next:` lines.",
  ["And it works on your own designs too. One command wraps any design and self-checking testbench as a new task."]),
 ("S9 End card", "slides/08_end.png (replace <REPO_URL> with the real link, or drop that line)", "Hold 3 s after the last word, fade out.",
  ["The same command runs on Cortensor's network with the cortensor-portal preset, and the rate-limit pacer works on its own for any OpenMinion agent on a free key.",
   "The code, the findings and the bug report are in the repository. Thanks for watching."]),
]

RESULT_FIXED = "The test now passes, so the fix is verified, not just claimed."
RESULT_NOT = "This time the patch did not pass. That result goes in our report as it is."


def ts(t):
    ms = int(round(t * 1000))  # whole milliseconds first, so a value never prints as ",1000"
    h, ms = divmod(ms, 3600000); m, ms = divmod(ms, 60000); s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def dur(line):
    return max(1.6, len(re.findall(r"[\w']+", line)) / WPS)


t, srt, tl, md, n = 0.5, [], [], [], 1
for sid, asset, how, lines in SCENES:
    start = t
    md.append(f"## {sid}\n*Visual:* `{asset}`\n")
    for ln in lines:
        text = ln.replace("[RESULT_LINE]", RESULT_FIXED)
        d = dur(text)
        srt.append(f"{n}\n{ts(t)} --> {ts(t + d)}\n{text}\n")
        md.append(f"- {ln}")
        n += 1; t += d + GAP
    t += 0.8
    md.append("")
    tl.append(f"| {ts(start)[:8]} to {ts(t)[:8]} | {sid} | `{asset}` | {how} |")
total = t + 2

open(os.path.join(V, "subtitles.srt"), "w").write("\n".join(srt))
words = sum(len(re.findall(r"[\w']+", l)) for *_, ls in SCENES for l in ls)
open(os.path.join(V, "narration.md"), "w").write(
f"""# SimFix Minion demo: English narration script

For an AI voiceover (any free TTS; a calm, neutral English voice). About {words} words,
{total / 60:.1f} minutes at a normal pace. The contest allows 1 to 5 minutes.

**[RESULT_LINE] in S5 depends on the real run.** Use the line that matches what the real clip shows:
- if the clip ends with `outcome: fixed` -> "{RESULT_FIXED}"
- otherwise -> "{RESULT_NOT}"
`subtitles.srt` has the "fixed" wording; change that one subtitle if the run did not fix it.
Never claim a result the clip does not show.

""" + "\n".join(md))
open(os.path.join(V, "timeline-table.md"), "w").write(
 "| Time (approx.) | Scene | Asset | What to do |\n|---|---|---|---|\n" + "\n".join(tl) + "\n")
print(f"{n - 1} subtitles, {words} words, ~{total:.0f} s")
