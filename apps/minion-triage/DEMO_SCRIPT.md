# Demo — shot list and how to record it again

The shipped video is `video/minion-triage-demo.mp4` (97 seconds, 1280×720).
It is rendered from the recorded run in `reports/` and
`runs/gateway-requests.jsonl` by `scripts/make_demo_video.py`, because the
builder environment has no screen recorder. Every number on screen comes from
those files.

| Time | Scene | What must be true |
| --- | --- | --- |
| 0:00 | Title | Project name, OpenMinion version, hackathon |
| 0:09 | The workflow | The four steps, and the two modes |
| 0:22 | The run | The command, then the three gateway calls with their real byte sizes and statuses |
| 0:37 | The result | The table for #1012, #1011, #1010, #1009 and one next action |
| 0:52 | What it wrote | `reports/*.md`, `reports/*.json`, `state/seen.json`, and "second run only sees new issues" |
| 1:06 | Findings | F-01…F-05 with the exact runtime quote |
| 1:23 | Closing | How to run it on Portal / Ollama / any compatible endpoint |

## Re-record with a real provider (preferred once a key exists)

```bash
# any metered key removes the pacing proxy entirely
openminion setup --provider cortensor-portal --model oss-20b --no-chat   # or groq, ollama, openai
export CORTENSOR_API_KEY=...

# tool-using run: 8 provider calls, ~40 s on Portal
minion-triage triage --repo openminion/openminion --limit 5 --mode tools --approve-labels ask

# session continuity probe: the answer must name #1012 and its severity
python scripts/check_session.py minion-triage-demo
```

Then replace the numbers in `scripts/make_demo_video.py`'s `build_scenes()`
with the new run's values (the script reads `reports/triage-*.json` and
`runs/gateway-requests.jsonl` automatically, so only the prose needs a check)
and re-render:

```bash
python scripts/make_demo_video.py
```

## What the video deliberately does not claim

- It does not show Portal: no Portal key was available during the build window.
  The model on screen is `gpt-oss-20b` over an OpenAI-compatible gateway, the
  same family as Portal's `oss-20b`.
- It does not show the tool-using mode with a live model: one tool turn needs 8
  provider calls and the key-less gateway allows one per 45 seconds, which is
  longer than a single demo run may take. The tool path, the approval gate and
  the runtime's failure mode are shown from the offline scripted run instead
  (`tests/run_scripted.py`, `docs/BUILDING_BLOCKS.md` §3–4).
