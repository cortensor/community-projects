# Demo video: shot list

The video is produced by one command, no screen recorder and no voice needed:

```
export GEMINI_API_KEY=...
bash scripts/record_demo.sh
```

`scripts/demo.sh` plays the scenes below in the terminal. `scripts/render_video.py` turns the recording
into `demo/demo.mp4` (1280x720). Each scene's caption stays in a bar at the top of the video. Model
waits are shortened, so the video stays under 5 minutes (about 2 to 3 minutes).

| # | Caption in the video | What happens on screen | Ivan does |
|---|---|---|---|
| 1 | SimFix Minion: an OpenMinion agent that fixes failing Verilog... | title | nothing |
| 2 | Six small RTL designs, each with a self-checking testbench that currently FAILS | `python -m simfix tasks` lists the 6 bugs | nothing |
| 3 | Task gray_code. The spec: | shows spec.md and the buggy dut.v | nothing |
| 4 | Real run, model: gemini... Watch for OpenMinion's approval prompt | real model runs: baseline sim FAIL, reads spec and RTL, proposes a patch | **types `y`** at `approve? [y/N]` |
| 4b | (same) | re-sim PASS, reviewer verdict, REPORT, "outcome: fixed (harness re-ran the sim)" | nothing |
| 5 | Decline path: I answer no, the design must stay untouched | onehot_check with `--deny`: outcome declined, design unchanged | nothing |
| 6 | SDK findings from 13 probes... | first 40 lines of probes/FINDINGS.md | nothing |
| 7 | Keyless reproduction... | `pytest -q`: 35 passed | nothing |
| 8 | Repo, findings and bug report in the README. Thanks! | end card | nothing |

If the real model fails a task, keep it in the video. It is honest, and the result goes into the
"What We Learned" part of the PR.

Before uploading, play `demo/demo.mp4` once. If it is wrong, rerun with `ALL=0 bash scripts/record_demo.sh`
to redo only the video.
