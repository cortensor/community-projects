# Cortensor Hackathon #5, brief as verified 2026-12-16

Sources read 2026-12-16 (no sign-in):
- Official docs: https://docs-v2.cortensor.network/ecosystem/hackathon-5/
  (page last updated 2026-10-07)
- OpenMinion SDK quickstart:
  https://www.openminion.com/docs/getting-started/quickstart-programmatic/
- OpenMinion Cortensor provider page (via search):
  https://www.openminion.com/docs/examples/providers/cortensor/
- Local lane records: ~/workspace/hackathons/HUNT-2026-12-14.md,
  BROWSER-SITTING-2026-12-16.md, shots/cortensor-joined.png

## What the official page says

- Build a small, working agent with the OpenMinion 0.1 Python SDK.
  Show it running, tell what worked, what broke, what should improve.
- The round tests OpenMinion building blocks: agent execution, models,
  tools, permissions, sessions, memory, skills, tasks, delegation,
  diagnostics. Each builder focuses on the parts their project uses.
- Objective: uses the OpenMinion 0.1 SDK as a meaningful part of its
  runtime; completes one useful, repeatable workflow; shows a real
  model-backed run in a short demo; identifies building blocks tested
  including bugs or rough edges.
- A polished frontend, multi-agent system, or production deployment
  is not required. A simple agent that works reliably can do well.
- Cortensor Portal is the encouraged hosted-model path for those with
  access. Portal is optional for qualification, access and capacity
  are limited, participants without access will not be penalized.
  Gemma4 needs coordination with the hackathon team.
- Prizes: $1,150 total, paid in $COR equivalent. 1st $500, 2nd $300,
  3rd $200, 4th $100, 5th $50. Half liquid upfront, half in a
  one-month staking lock. Awards are discretionary.
- How to participate: fork, clone, star the official OpenMinion repo;
  follow OpenMinion and Cortensor on GitHub and X; build and test with
  a real model; submit a PR linking the public project and materials
  to the dedicated Hackathon #5 repository (URL to be added before
  kickoff, still TBD on the docs page); include a 1 to 5 minute demo
  video.
- Submission checklist for the PR: public source repository and README
  with setup and run instructions; short explanation of the OpenMinion
  SDK workflow; one working example and a 1 to 5 minute demo video;
  a Building Blocks Tested note; a What We Learned note with
  actionable feedback. Bugs need repro steps, expected and actual
  behaviour, safe evidence.
- Evaluation: working functionality and useful outcome 25%,
  meaningful OpenMinion SDK usage 20%, reproducibility and demo
  quality 20%, building-block findings and improvement feedback 25%,
  relevance to Cortensor builder workflows 10%. Portal or Gemma4
  testing, reproducible bugs, fixes, reusable tools, tests, and docs
  improvements may get bonus consideration.
- AI-assisted development is allowed; participants should be able to
  explain and demonstrate what they built.
- Terms: controlled access Mainnet Full Alpha, properly licensed code
  and data, secrets and private data out of public submissions,
  identity or eligibility checks possible for prize distribution.

## Dates and entry state (local records)

- DoraHacks listing 2418, deadline Dec 19, 2026 10:59 EAT per local
  hunt records (docs page timeline still says TBD, so the DoraHacks
  date governs). Joined Dec 16 per task context and
  shots/cortensor-joined.png. Ethiopia not excluded on the page.
- Public repo, demo video, and build report flagged in local records.
  The docs page frames submission as a PR to a dedicated Hackathon #5
  repo whose URL was TBD; the parent browser sitting must check the
  DoraHacks page for the live submission route before filing.

## SDK facts used

- Published SDK: openminion==0.1.25, Python 3.11+.
- Public imports: Agent, tool, Handoff, subagent, ProviderError,
  TurnTimeoutError, AgentOutputValidationError from the package root.
- Provider presets include cortensor-portal (model oss-20b, endpoint
  https://api.cortensor.app/v1, CORTENSOR_API_KEY) and
  cortensor-router (model gpt-oss-20b, direct router completions
  endpoint, CORTENSOR_API_KEY), plus ollama, openai, openrouter, and
  custom-openai-compatible. Verified live with
  `openminion setup --list-providers --json` on satira-twin.
- Echo provider verifies wiring only, it is not a model.
