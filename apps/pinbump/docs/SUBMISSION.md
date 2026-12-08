# Submission: Cortensor Hackathon #5

- Hackathon: https://dorahacks.io/hackathon/2418/detail (deadline 2026-12-19 07:59 UTC)
- Project: PinBump, an OpenMinion upgrade advisor
- Standalone repo: https://github.com/rimurut12x-droid/pinbump
- Submission PR: to `cortensor/community-projects`, from `rimurut12x-droid:dev-rimurut12x-droid`, adding `apps/pinbump/`
- Demo video: <!-- VIDEO_URL -->
- DoraHacks BUIDL: <!-- BUIDL_URL -->

## Checklist (from the hackathon page)

- [x] Public source repository and README with setup and run instructions (`README.md`: Setup, Run)
- [x] Short explanation of the OpenMinion SDK workflow (`README.md`: OpenMinion SDK workflow)
- [x] One working example: `examples/legacy-app` (pinned `openminion==0.1.18`) and the recorded live report `docs/demo-run-report.md`
- [x] 1-5 minute demo video showing a real model-backed run (83 s; local file `cortensor-5/video/out/pinbump-demo.mp4`, upload pending)
- [x] Building Blocks Tested note (`FINDINGS.md`)
- [x] What We Learned note with actionable product feedback (`WHAT_WE_LEARNED.md`)

## Evaluation mapping

| Criterion | Weight | Where |
| --- | --- | --- |
| Working functionality and useful outcome | 25% | `uv run pinbump examples/legacy-app --apply`; report in `examples/legacy-app/UPGRADE_REPORT.md` |
| Meaningful OpenMinion SDK usage | 20% | `pinbump/agent.py`: Agent, read-only and dangerous tools, approval callback, output_type, subagent, sessions, forced_tools, error types |
| Reproducibility and demo quality | 20% | `uv sync`, `pinbump setup groq`, offline `pytest`, offline `probes/` |
| Building-block findings and feedback | 25% | `FINDINGS.md`, `WHAT_WE_LEARNED.md` |
| Relevance to Cortensor builder workflows | 10% | every Hackathon #5 project pins an `openminion` 0.1.x release; PinBump checks the upgrade |

## Not covered

- Cortensor Portal / Gemma4: no access during the build.

## Steps left for the user

1. Upload `pinbump-demo.mp4` to YouTube (unlisted) and replace `VIDEO_URL` in the PR text.
2. Open the PR with the compare link and paste `docs/PR_DESCRIPTION.md` (title on its first line).
3. Optional: file `docs/UPSTREAM_ISSUE_DRAFT.md` on openminion/openminion.
4. Optional: DoraHacks BUIDL on or after 2026-12-10 (account BUIDL limit), linking the repo, PR and video.
