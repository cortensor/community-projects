# Product

<!-- impeccable:product-schema 1 -->

All facts below are inferred from the build brief (no interview possible: autonomous hackathon entry, no one answers questions).

## Platform

web

## Stack
delegated: Python stdlib HTTP server + one static HTML/CSS/JS page, no build step (the agent runtime is Python; one Fly machine, cold start under 5 s).

## Users
Primary: hackathon judges from the Cortensor / OpenMinion team, opening the link cold, often on a laptop, sometimes a phone, with a few minutes per entry. Secondary: OpenMinion docs maintainers who want the list of broken examples and the fixes.

## Product Purpose
docsrun runs every code example in a docs tree exactly as written in a clean sandbox, then has an OpenMinion agent explain each failure and propose a fix, and re-runs the fix before calling it verified. Success: a stranger sees in seconds how many OpenMinion 0.1.25 docs examples run, why the rest fail, which fixes were proven, and can run one example live.

## Positioning
Every claim is executed, not reviewed: the baseline is the docs run as written; fixes count only when the sandbox re-run passes; each verdict carries the model request ids.

## Operating Context
Judged on: working functionality, meaningful OpenMinion SDK usage, reproducibility and demo quality, building-block findings, relevance to Cortensor builder workflows.

## Capabilities and Constraints
- Live LLM calls only through a capped relay (gpt-6-luna, $10 cap, 30 req/min); cached real results shown when the cap is hit.
- One live run at a time.
- Numbers come from one generated numbers.json.

## Brand Commitments
Credit line "Built by Touko Ursin with AI agents (Claude)". No company name on public pages.

## Evidence on Hand
Real run records (review-1.json, baseline-1.json), Portal request ids (findings-portal.md). No users, testimonials or adoption: never imply any.

## Product Principles
- Show the run, not the claim.
- One question per screen.
- Every number links to the records behind it.
