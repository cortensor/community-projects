# Submission texts

The texts used for the community-projects pull request and the DoraHacks BUIDL. Each was posted only
after the owner's go.

## Checklist (from the Hackathon #5 rules)

- [x] Public repo (https://github.com/Nailer/rehearsal), `PROJECTS.yml` filled in
- [x] Starred and forked `openminion/openminion` (Nailer)
- [x] Followed `openminion` and `cortensor` on GitHub (as Nailer) and on X (16 Dec)
- [x] Live rehearsals with a real model: eight runs on Cerebras `gpt-oss-120b`; three recordings in `examples/recordings/` (one a PASS) replay to the same result
- [x] Demo video, 4 minutes 47 seconds and narrated, including the passing skill and `admit`: [watch](https://cdn.jsdelivr.net/gh/Nailer/rehearsal@c59a271/docs/demo/rehearsal-demo.mp4) · [file](https://github.com/Nailer/rehearsal/blob/main/docs/demo/rehearsal-demo.mp4)
- [x] Issues filed upstream for the new findings: [#1184](https://github.com/openminion/openminion/issues/1184), [#1185](https://github.com/openminion/openminion/issues/1185), [#1186](https://github.com/openminion/openminion/issues/1186), [#1187](https://github.com/openminion/openminion/issues/1187), plus live numbers on [#719](https://github.com/openminion/openminion/issues/719#issuecomment-7735757067) and evidence on [#1170](https://github.com/openminion/openminion/issues/1170#issuecomment-7735945594) (15 Dec, as Nailer); corrections on [#1184](https://github.com/openminion/openminion/issues/1184#issuecomment-7770940017) and [#1185](https://github.com/openminion/openminion/issues/1185#issuecomment-7770941051) (16 Dec); F7 filed as [#1219](https://github.com/openminion/openminion/issues/1219) (16 Dec)
- [x] Anyone can try it with no key: `./try.sh`, or one click in [GitHub Codespaces](https://codespaces.new/Nailer/rehearsal?quickstart=1); CI runs `./try.sh --all` in the Codespaces image on every push (18 Dec)
- [x] PR to `cortensor/community-projects` adding `apps/rehearsal/`: [#213](https://github.com/cortensor/community-projects/pull/213) (16 Dec)
- [x] DoraHacks BUIDL submitted: [dorahacks.io/build/54957](https://dorahacks.io/build/54957) (16 Dec, under review; logo `docs/logo.png`)
- [x] AI assistance disclosed (README, "How this was built")

## PR to cortensor/community-projects

**Title:** `[Hackathon #5] feat(apps): add rehearsal (v0.1.2, MIT, openminion==0.1.26)`

**Body:**

```markdown
## Summary
Adds **`rehearsal` (`v0.1.2`, MIT)** under `apps/rehearsal/` for **Cortensor Hackathon #5**: dress rehearsals for
OpenMinion agent skills. It plays practice requests through a real OpenMinion `Agent` and reports whether the skill
was picked at the right moments, how much of its recipe actually reached the model, and whether the answers followed
it (graded by a typed `Agent[str, JudgeReport]`). Every model call is recorded for key-free replay, and
`rehearse admit` switches a skill on only with a passing report as its verification evidence.

- **Public repo:** https://github.com/Nailer/rehearsal
- **Demo video (4 min 47 s, narrated):** https://cdn.jsdelivr.net/gh/Nailer/rehearsal@c59a271/docs/demo/rehearsal-demo.mp4 (plays in the browser; the file is `docs/demo/rehearsal-demo.mp4` in the repo)
- **Try it (no key, a few minutes):** `./try.sh` in a clone, or in the browser: https://codespaces.new/Nailer/rehearsal?quickstart=1
- **DoraHacks BUIDL:** https://dorahacks.io/build/54957
- **OpenMinion SDK:** `openminion==0.1.26` (Python 3.11+; built and tested on 3.12, macOS; CI on Linux)
- **Tests:** 51 (`pytest`), 7 of them through the real OpenMinion runtime, including key-free replays of all three saved live runs
- **Live runs:** Cerebras `gpt-oss-120b`, eight rehearsals of 8 practice requests (64 turns). Three recordings are in
  `examples/recordings/` and replay with no key to the same result. The six of the planning skill FAIL,
  explained below; a short skill written to fit passes, and `rehearse admit` switches it on.

## Headline findings
- **The model gets ~120 tokens of a selected skill.** OpenMinion stores the whole recipe, but in a plain SDK turn
  the model receives a block of about 120 tokens, then `[truncated]` (`skills_tokens=120`). 21 of 23 skills
  in OpenMinion's repo (its 22 examples and one docs skill) are cut off, and none of their 55 checks arrives
  word for word. Filed as openminion#1184; an OpenMinion team member confirmed the cut and found a second
  cause (the plan phase leaves the checks out by design).
- **Following that advice helps only so far.** A revised copy with its checks in the Skill Card got all three to
  the model; checks passed rose from 22% to 58%, but the plans still ignored "2-5 checkpoints", so it still FAILs
  and `rehearse admit` refuses it. We did not lower the pass mark or change the judge.
- **A skill written to fit passes.** `release-notes-compact` keeps its whole recipe in the ~120-token block, so
  all of it reaches the model. Live on 16 Dec it passed both runs (8 of 8 right picks and 11 of 12 checks each
  time); `rehearse admit` then switched it on (`verified`), which also exposed a path bug in our own `admit`,
  fixed in v0.1.2.
- **OpenMinion swapped 15 of 64 live answers for a canned "please restate the task" reply** while reporting the
  turn as completed (known: #719, #895; our numbers added), and **showed 3 users the model's raw tool-call JSON**
  (new; filed as openminion#1219). Rehearsal flags both and grades what the model wrote.
- `skill test` says "passed" by default for 21 skills that fail its own portable-format check (by design, the
  maintainers say; they treat the output as unclear), and the picker is not shown front-matter `when_to_use`
  (filed as #1185, #1186; plus #1187 to name the selected skill in the result). All four were triaged by the
  OpenMinion team as `maintainer-investigation`. Details, their replies and reproduction steps: `docs/FINDINGS.md`.

## Hackathon #5 checklist
- [x] Starred & forked `openminion/openminion`
- [x] Followed `openminion` + `cortensor` on GitHub and X
- [x] Uses `openminion==0.1.26` as the core runtime: `Agent`, `agent_id` profiles + `skill_catalog`, typed
      `output_type`, `approval_callback`, `ProviderError`/`TurnTimeoutError`/`AgentOutputValidationError`, run
      metadata/stats, `openminion setup`, skill `test`/`ingest`/`admit`/`show`, LLM skill selection
- [x] `BUILDING_BLOCKS_TESTED.md`, `WHAT_WE_LEARNED.md`, `docs/SDK_WORKFLOW.md`, `docs/FINDINGS.md`
- [x] `README.md` with setup and run steps, one working example (`examples/rehearsals/plan-checkpoints.yaml`), and
      `./try.sh`, which runs the key-free demo end to end (also one click in GitHub Codespaces)
- [x] `PROJECTS.yml`, `STATUS.md`, `RELEASE.md`, `LICENSE` (MIT)
- [x] No secrets committed (keys are read from `.env`, which is git-ignored, and never written to recordings)
- [x] Built with AI assistance (Claude Code), disclosed in the README

🤖 Generated with [Claude Code](https://claude.com/claude-code)
```

## DoraHacks BUIDL description

Posted on 16 Dec as https://dorahacks.io/build/54957 (Default Track, under review). The long description there expands this
text into sections: the problem, how it works, what it found, tech stack, hackathon requirements, honest
limits and links.

**Name:** Rehearsal

**One-liner:** Dress rehearsals for OpenMinion agent skills: does the agent pick the skill, get the whole recipe, and follow it?

**Description:**

Rehearsal gives OpenMinion agent skills a dress rehearsal before you switch them on. It plays practice
requests (some that should use the skill, some that should not) through a real OpenMinion `Agent`, records
every model call, and answers three questions: does the agent pick the skill at the right moments, does the
whole recipe reach the model, and do the answers follow the skill's own checks (graded by a typed judge agent)?
It prints a scorecard, keeps a recording anyone can replay with no key, and switches a skill on only with a
passing report as its verification evidence. A free check (`rehearse check`) needs no key at all.

What it found on `openminion==0.1.26`: the model receives only ~120 tokens of a selected skill, so steps after
the first and the Checks section never arrive (21 of 23 skills in OpenMinion's repo are cut off). In six
live runs of a planning skill on Cerebras `gpt-oss-120b` (48 turns), OpenMinion swapped 12 answers for a canned reply while reporting
success, and showed 3 users the model's raw tool-call JSON. We then followed our own advice: a revised skill got
all its checks to the model and passed 58% of them, up from 22%, but still failed, and Rehearsal refused to admit
it. A short skill written to fit that block then passed both its live runs (8 of 8 picks and 11 of 12 checks
each time), and Rehearsal admitted it. Five findings are filed upstream (openminion#1184–#1187 and #1219),
with reproduction steps and replayable recordings; an OpenMinion team member triaged all four, confirming the
120-token cut, and later confirmed our evidence on #719 and #1170.

Built with AI assistance (Claude Code), disclosed in the README.

Links: repo https://github.com/Nailer/rehearsal · demo video https://cdn.jsdelivr.net/gh/Nailer/rehearsal@c59a271/docs/demo/rehearsal-demo.mp4 · try it in the browser https://codespaces.new/Nailer/rehearsal?quickstart=1 · community-projects PR https://github.com/cortensor/community-projects/pull/213
