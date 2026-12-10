# Submission checklist: Cortensor Hackathon #5

Deadline: 18 Dec 2026 23:59 Pacific (19 Dec 08:59 Lagos).

| Requirement (from the hackathon page) | Where | Status |
|---|---|---|
| Uses the OpenMinion 0.1 Python SDK as a meaningful part of its runtime | `docs/SDK_WORKFLOW.md` | Done |
| One useful, repeatable workflow | `tripwire policy`, `tripwire inject`, `tripwire demo` | Done |
| Real model-backed run | `runs/full2/`, `runs/full3/` (2 x 132 runs, gpt-oss-20b) | Done |
| Public source repository | github.com/0xNexuz/tripwire | **Private today.** Must be public before the PR |
| README with setup and run instructions | `README.md` | Done |
| Short explanation of the SDK workflow | `docs/SDK_WORKFLOW.md` | Done |
| One working example | `tripwire demo` (offline), `examples/layer_a_probe.py` | Done |
| 1-5 minute demo video | `docs/demo/tripwire-demo.mp4` (2:11) | Done; includes a live screen capture of run 2 starting; other terminal scenes are captured / replayed output, labelled on screen |
| Building Blocks Tested note | `docs/BUILDING_BLOCKS_TESTED.md` | Done |
| What We Learned note | `docs/WHAT_WE_LEARNED.md` | Done |
| Fork, clone and star the official OpenMinion repository | github.com/OpenMinion/openminion | To do (account owner) |
| PR to the dedicated Hackathon #5 repository | github.com/cortensor/community-projects, folder `apps/tripwire/`, from a fork on branch `dev-0xNexuz`; README, STATUS.md, RELEASE.md, PROJECTS.yml, MIT | Files ready; PR to open (account owner) |
| Security-sensitive finding shared privately | Draft prepared, not in this repo | To do before going public |
| Delegation check on a real model | `runs/deleg1/` (48 runs, gpt-oss-20b) | Done |
| Portal / Gemma4 (optional, bonus consideration) | `tripwire inject --provider portal` | Not run (no key) |

## Before making the repository public

One security-sensitive finding is withheld. Its probe, test and description were removed from the tree on
2026-12-10, but earlier commits still contain them. Make the repository public only after the history has been
rewritten to a clean commit, or after the hackathon team has cleared the finding.
