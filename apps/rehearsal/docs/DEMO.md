# The demo video

[`rehearsal-demo.mp4`](https://github.com/Nailer/rehearsal/blob/main/docs/demo/rehearsal-demo.mp4): 3 minutes 10 seconds, 1920×1080, no sound. GitHub only offers it
as a download; [this link](https://cdn.jsdelivr.net/gh/Nailer/rehearsal@2ec86b7/docs/demo/rehearsal-demo.mp4) plays it in the browser (the jsDelivr CDN serving the same file from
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
5. A closing card with the findings filed upstream.

The video was made before our first passing rehearsal (16 Dec, evening): a short `release-notes-compact`
skill passed two live runs and `rehearse admit` switched it on. Those runs are not in the video; the first
one's recording is in the repo and replays to PASS with no key (README, Quick start, step 2).

## How it was made

Every terminal scene is a real command, recorded on 15 Dec 2026 with
[`castrec.py`](demo/castrec.py), which runs the command in a pseudo-terminal and saves an asciicast v2
file ([`casts/`](demo/casts)). [`castrender.py`](demo/castrender.py) draws those recordings frame by
frame and adds the title cards and captions from [`storyboard.json`](demo/storyboard.json). The only
change to the footage is shortening waits: any pause longer than 1.5–2 seconds is cut to that length.
The live run took 10 minutes; the clock at the top right of each scene shows the real elapsed time.

The recordings and the renderer are in the repo, so the video can be checked against them, or rebuilt
(needs Pillow, ffmpeg and the Menlo font, so macOS):

```bash
python docs/demo/castrender.py docs/demo/storyboard.json docs/demo/rehearsal-demo.mp4
```

Scene 3's run is the one whose recording is in `examples/recordings/plan-checkpoints-revised.jsonl`;
scene 2 replays `examples/recordings/plan-checkpoints.jsonl`.
