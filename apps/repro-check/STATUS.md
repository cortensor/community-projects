# Project Status – repro-check

**Maintainer:** @run58669-maker
**Current Version:** v0.1.0
**Status:** Active

## Current state

- Command-line tool: `python repro_check.py <draft.md>` prints `ready`, `needs_work` or `likely_duplicate` with the passages and issue numbers behind it, and saves the run as JSON.
- One turn, one OpenMinion `Agent`, two tools (`search_issues`, `submit_verdict`), `forced_tools=["search_issues"]`, pinned to `openminion==0.1.25`.
- 45 tests for the application's rules (`python -m pytest tests -q`), no model and no network needed.
- Recorded session on `gemini-3.1-flash-lite` (free tier), 2026-12-03 21:02-21:14 JST: four drafts, four correct verdicts (`demo/transcript.txt`, `runs/`).
- Second recorded session on the same model at commit `29c06fe`, 2026-12-04 18:37-18:42 JST: one run per draft under the current rules (`demo/transcript_2.txt`, `runs/20261204-*.json`). All four came out `likely_duplicate`; the two config-path drafts now match #976, which was filed after the first recording.
- Three findings about OpenMinion while building it. Two were already reported (#719; #717 and #759), found by this tool before filing; I added measurements as comments on #719 and #759. The third is filed as openminion/openminion#976.

## Next steps

- Record the demo again on a larger model when its free daily quota allows. The attempt on `gemini-3-flash-preview` on 2026-12-04 produced no verdict (turn timeout, then HTTP 503, then the per-day quota was used up).
- Follow-up questions in the same session ("what would make this ready?").
- An approval-gated tool that writes the improved draft to a file.

## Known issues

- The model can point at a real sentence of the draft that does not prove the item. On `gemini-3.1-flash-lite` the careless draft `samples/report5.md` was judged `ready` in 2 of 4 runs.
- One provider preset (`gemini`), free-tier models only. Cortensor Portal and Router presets are not tested (no key).
- Anonymous GitHub search is limited to 10 requests a minute; one tool call uses at most two.
