# Project Status – Release Minion

**Maintainer:** @HoangKhai17
**Current Version:** v0.1.0
**Status:** Active (Cortensor Hackathon #5 submission)

## Current State

- Working CLI that drafts grounded, categorized release notes from a git range and writes `CHANGELOG.md` only after OpenMinion's action-policy approval.
- Built on `openminion==0.1.25`. Demo and tests used a local Ollama `qwen2.5:7b` model (CPU). The app is provider-neutral and can be pointed at Cortensor Portal or a Router with a config change only.
- 14 unit tests pass without a model. A live end-to-end test is opt-in (`RELEASE_MINION_LIVE=1`).
- Demo video: `demo/release-minion-demo.mp4` (2:17, real model-backed run).

## Next Steps

- Split mixed items in the breaking-change guard so only the breaking commit is moved.
- Optionally teach the drafter to call `show_commit` when a subject line is unclear.
- Re-run the live path against Cortensor Portal or a Router if access is granted.

## Known Issues

- On small local models, `forced_tools` often does not force a first tool call (OpenMinion #724, #909). The grounding check and same-session repair turn catch invented shas.
- `AgentRunResult.text` is prefixed with `openminion: ` (OpenMinion #567); typed output relies on JSON-object recovery.
- Default Ollama timeout (60 s) is too short for CPU inference; `scripts/setup_local.sh` raises it.
- See `BUILD_NOTES.md` for reproductions and product feedback.
