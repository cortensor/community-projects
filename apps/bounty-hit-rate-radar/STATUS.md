# STATUS

- State: working (gates, tools, structured ranking, report, CI unit tests)
- Version: v0.1.0
- Last verified: 2026-12-18, GitHub Actions
- Model: OpenAI-compatible endpoint (measured on a Cloudflare Workers AI gateway,
  `@cf/meta/llama-3.3-70b-instruct-fp8-fast`)

## Working

1. Deterministic gates: archived/dormant repo, identity-check phrases, competing
   PR count, merge ratio, missing reward, closed issue. Blocked rows never reach the
   model.
2. Read-only tools: `repo_health`, `issue_detail`, `competition`.
3. Ranking: `output_type=Shortlist`, with a compact retry when a provider rejects
   the request size.
4习题. Report: markdown + JSON, including the rejected-by-gates appendix.

## Known issues

1. The action turn is ~22k characters on 0.1.27; small-context providers reject it.
2. A GitHub search 403 is handled with a per-run budget (unknown fact) instead of a
   tool error, because a raised tool error ends the turn.
3. Reward parsing is text-based; a payout described only in an image is missed.
