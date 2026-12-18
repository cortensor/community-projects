# Status

- Version: v0.1.0 (Cortensor Hackathon #5 submission)
- State: working. End-to-end demo runs against the OpenMinion 0.1.25 Python
  SDK with free OpenRouter models; see `demo-log.md` and `out/results.json`
  for the latest recorded run, and `docs/demo/` for the demo video.
- Known limits:
  - `Agent.run` is text-only in SDK 0.1, so the model judges tool
    measurements, never pixels. Hands/anatomy can only be flagged REVIEW.
  - The contour-based hero-subject heuristic does not discriminate on the
    sample images (returns 0); the agent is instructed to ignore it.
  - Free-tier model quota (50 requests/day without credits) caps how often
    a full 5-image demo can run; the runner spaces images 45 s apart and
    falls back through a free-model list.
- Roadmap: a real hand/anatomy detector tool, batch directory mode with a
  summary CSV, and a Cortensor Portal provider profile once access opens.
