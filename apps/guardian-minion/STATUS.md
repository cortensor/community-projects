# Guardian Minion — Status

- Version: v0.1.0
- Status: active
- Submitted for Cortensor Hackathon #5 (19 Dec 2026)
- Runtime: OpenMinion 0.1 Python SDK (`openminion==0.1.24`), Python 3.11+
- Tests: 48/48 passing
- Source repo: https://github.com/trapjack212-spec/guardian-minion
- Demo: `demo/guardian-minion-demo.mp4` in the source repo (2m25s, real
  model-backed run, Pollinations free tier, no key). The video file is not
  duplicated in this PR to keep it text-only; see the source repo link above.

## Known issues / notes
- Replies go to a local mock outbox only — no real email is ever sent.
- Free-tier model limits (16k-char cap, rate limits) are handled with
  backoff; see `docs/BUILDING-BLOCKS.md`.
