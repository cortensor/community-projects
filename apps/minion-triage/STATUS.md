# Status

- **Version:** 0.1.0 (Cortensor Hackathon #5 submission)
- **State:** Working. Full live runs verified end-to-end against
  `openminion/openminion` (fetch → classify → highlights → approval-gated
  save) with a real model: Gemini 2.5 Flash, reached through the bundled
  OpenAI-compatible shim (`tools/gemini_shim.py`) because the SDK's
  llmctl provider-plugin path cannot currently be selected from an agent
  profile (see WHAT_WE_LEARNED.md).
- **Tests:** 7 offline pytest tests passing (tools, rendering, schema,
  highlights sanitation).

## Known issues

- The runtime's completion judge intermittently refuses structured-output
  turns ("I could not safely update the task conditions…"). MinionTriage
  absorbs this with a retry ladder and an explicit, clearly-marked
  fallback entry per issue — a run never silently drops an issue.
- Free-tier Pollinations (the zero-config profile in `agents.json`) rate
  limits anonymous callers to roughly one reply per 45 s per IP; the
  bundled pacing proxy (`tools/pollinations_pacer.py`) makes runs
  possible but slow (~15–25 min). Use a provisioned provider for
  interactive use.
- GitHub API unauthenticated rate limit is 60 requests/hour per IP; set
  `GITHUB_TOKEN` for heavier use.
- Classification quality depends on the model; the schema is enforced,
  the judgement is the model's.

## Roadmap

- Optional: post suggested labels back to GitHub behind a second approval.
- Cron-scheduled digests (OpenMinion `CronScheduler`) for daily triage.
- Upstream: make llmctl-registered providers selectable from agent
  profiles (the plugin registers and loads today; the runtime factory's
  provider allow-list is what blocks it).
