# The demo video

[`rehearsal-demo.mp4`](https://github.com/Nailer/rehearsal/blob/main/docs/demo/rehearsal-demo.mp4): 4 minutes 47 seconds, 1920×1080, narrated by a computer voice. GitHub only offers it
as a download; [this link](https://cdn.jsdelivr.net/gh/Nailer/rehearsal@c59a271/docs/demo/rehearsal-demo.mp4) plays it in the browser (the jsDelivr CDN serving the same file from
this repo).

## What it shows

1. **Free check, no key** (`rehearse check examples/skills/plan-checkpoints examples/skills/plan-checkpoints-revised`).
   OpenMinion stores all 8 steps and checks of its own example skill, but the model gets a ~116-token block:
   12% of it word for word, and none of the three checks word for word. Our revised copy moves the checks
   into the Skill Card, and all three arrive.
2. **A real rehearsal, replayed with no key** (`rehearse replay examples/rehearsals/plan-checkpoints.yaml
   examples/recordings/plan-checkpoints.jsonl`). The recorded live run of the original skill on Cerebras
   `gpt-oss-120b`: 7 of 8 right picks, 2 answers swapped for a canned reply, 1 shown as raw JSON, and
   verdict FAIL with 2 of 9 checks passed.
3. **A live run of the revised copy** (`rehearse run examples/rehearsals/plan-checkpoints-revised.yaml
   --provider cerebras`). 8 of 8 right picks and 7 of 12 checks passed (58%): still FAIL, because every
   plan had more than 5 checkpoints.
4. **`rehearse admit` refuses it** (exit code 1): only a passing rehearsal can switch a skill on.
5. **A skill written to fit passes, replayed with no key** (`rehearse replay examples/rehearsals/release-notes-compact.yaml
   examples/recordings/release-notes-compact.jsonl`). A short card first says what the skill is: two steps and three
   one-line checks, 104 tokens, so OpenMinion delivers all of it. The recorded live run of 16 Dec: 8 of 8 right picks,
   the whole skill reached the model, 11 of 12 checks passed (the miss is real: "Project Falcon"), 2 answers swapped
   for OpenMinion's canned reply, and verdict PASS.
6. **`rehearse admit` switches it on**, with that replay's report as the evidence (a replay counts only when it
   reproduced its recording with the same skill and plan). It ran in a throwaway OpenMinion home made for the
   recording: `OPENMINION_HOME` and `OPENMINION_DATA_ROOT` pointed at an empty folder, which the screen does not
   show. `openminion skill show` then lists the skill as `verified`.
7. A closing card with the findings filed upstream, and how to try it.

## How it was made

Every terminal scene is a real command, recorded on 15 Dec 2026 (scenes 1–4) and 18 Dec 2026 (scenes 5–6) with
[`castrec.py`](demo/castrec.py), which runs the command in a pseudo-terminal and saves an asciicast v2
file ([`casts/`](demo/casts)). [`castrender.py`](demo/castrender.py) draws those recordings frame by
frame and adds the title cards and captions from [`storyboard.json`](demo/storyboard.json). The footage
changes in two ways only: any pause longer than 1–2 seconds (set per scene) is cut to that length, and the
picture holds still while a spoken line finishes (see below).
The live run took 10 minutes; the clock at the top right of each scene shows the real elapsed time.

**The voice** is a computer voice, added on 18 Dec: macOS `say` with the Serena (Premium) voice, at 182 words
a minute. Each card and caption in `storyboard.json` has a `say` line: what the caption says, sometimes
shorter, in words that read aloud well ("Open Minion", "two to five"). A caption stays on screen until its line has been
spoken; where the recording reaches the next caption sooner, the frame holds. The sound track is normalised
to −16 LUFS. Without the storyboard's `voice` entry, the renderer makes the silent version.

The recordings and the renderer are in the repo, so the video can be checked against them, or rebuilt
(needs Pillow, ffmpeg, the Menlo font and the Serena (Premium) voice, so macOS; voices are added in System
Settings → Accessibility → Spoken Content → System voice → Manage Voices):

```bash
python docs/demo/castrender.py docs/demo/storyboard.json docs/demo/rehearsal-demo.mp4
```

Scene 3's run is the one whose recording is in `examples/recordings/plan-checkpoints-revised.jsonl`;
scene 2 replays `examples/recordings/plan-checkpoints.jsonl`. Scene 5 replays
`examples/recordings/release-notes-compact.jsonl`, and scene 6 admits the report that replay wrote.
