# Project Status: Preflight

**Maintainer:** @qkrrkdhzdl-arch
**Current Version:** v0.1.0
**Status:** Active (Cortensor Hackathon #5 entry)

## Current state
- Two-turn OpenMinion 0.1 agent (`openminion==0.1.27`): analysis turn with two READ_ONLY tools and a Pydantic `SubmissionReview`, then an approval-gated `write_report` turn
- Nine-criterion rubric: README setup/run/workflow, license, secrets and `.gitignore`, tests, working example, demo video, Building Blocks Tested, What We Learned, OpenMinion 0.1 SDK usage
- Deterministic scan in `preflight/checks.py`: README signals, LICENSE, `.gitignore`, tests, example entrypoints, `openminion` pins, `@tool` decorators, demo links, redacted secret hits, path-safe file reads
- Retry wrapper for OpenMinion's closure-gate failure and for answers that skip the review JSON
- 5 unit tests (`python -m pytest -q tests`), MIT license, Markdown report renderer
- Real-model runs recorded 2026-12-19 with `gpt-6-astra` via an OpenAI-compatible relay: verdict `not_ready`, score 40-47/100 on the bundled deliberately incomplete sample; demo video 2:42 in the standalone repo

## Next steps
- Test on Cortensor Portal / Router (`cortensor-portal`, `cortensor-router` presets) if access is granted
- Optional JSON schema output for providers that support `response_format`
- Drop the retry wrapper and the identity/relay workarounds as OpenMinion addresses findings 1, 2, 3 and 5 in WHAT_WE_LEARNED.md

## Known issues
- OpenMinion 0.1.27 silently truncates `Agent(instructions=...)` to the ~200-token identity budget; workaround: put the rubric and output contract in the user message and repeat the rubric in the first tool result
- Closure gate (`ClosureJudgment`) gets one structured attempt and fails the turn opaquely; handled by retrying on a fresh session
- Provider config `headers` is not forwarded by the OpenAI adapter; a local relay (`scripts/relay_proxy.py`) is required for gateways needing an extra header
