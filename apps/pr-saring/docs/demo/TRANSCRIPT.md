# PR Saring — demo video transcript

Video: `pr-saring-demo.mp4` (1m 52s, 1280×720). A real screen recording of
a live run — no staging, no mock data. The agent reviews a real open pull
request on `OpenMinion/openminion` with a real model.

## What the video shows

**0:00 – 0:05 — Setup.**
The command that runs the demo:

```
PR_SARING_PROVIDER=openrouter ./run.sh review OpenMinion/openminion 894
```

Target: PR #894, "fix(llm): fall back to direct HTTP client when proxy env
is unparseable", by afif-3 (+51 / −1, 2 files). Model:
`nvidia/nemotron-3-ultra-550b-a55b:free` via OpenRouter (free tier).

**0:05 – 1:30 — The agent works.**
The investigator agent reads the PR metadata, file list and diff, recalls
its own past reviews of the same repo from `memory.json`, and reasons over
the change with the model. The CLI is quiet by design — it prints only the
final verdict — so the screen shows a progress indicator while the model
thinks (about 80 seconds for this run).

**~1:30 — Verdict.**
The run finishes and prints:

```
Verdict: approve (0 findings, 81.3s, model nvidia/nemotron-3-ultra-550b-a55b:free)
```

**1:30 – 1:52 — The review.**
The full `review.md` is shown on screen: the verdict summary, the checks
table (tests included: yes; docs updated: no; secrets risk: no; breaking
change: no), and zero findings — "the diff looks clean."

## Narration (for the voice-over, if re-recorded with audio)

> "PR Saring reviews pull requests with the OpenMinion SDK. Here it
> reviews a real PR on the OpenMinion repo itself — a fix for the same
> proxy-env crash class we hit while building it. The agent reads the
> metadata, the files and the diff, recalls its past reviews of this repo,
> and returns a structured verdict: approve, with zero findings, in about
> eighty seconds. The review is saved as Markdown and JSON, and remembered
> for the next review of the same repo."

## Notes

- This was the second live run of PR #894 (first run 16:46 WIB, this one
  16:49 WIB). Both returned **approve, 0 findings**. The second review is
  slightly richer — it names the `_build_httpx_client()` helper and the
  linked issue #893 — because the agent recalled the first review.
- The `--post` step (posting the review as a PR comment) is NOT shown: it
  needs a human approval first and writes to someone else's repo, so it
  was deliberately left out of the demo run.
- The review the agent produced is in
  `runs/OpenMinion-openminion-pr894/review.md` and `review.json`.
