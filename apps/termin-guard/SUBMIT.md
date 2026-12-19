# Submit steps (user) — deadline TODAY 19 Dec 14:59 WIB

Verified requirements (official docs https://docs-v2.cortensor.network/ecosystem/hackathon-5/):
public repo + README, SDK workflow explanation, working example, 1–5 min demo
video, Building Blocks Tested, What We Learned. Prize $1,150 top-5 in $COR
(50% liquid, 50% 1-month staking lock). DoraHacks: https://dorahacks.io/hackathon/2418/detail
Submission PR target: cortensor/community-projects, folder `apps/termin-guard`
(pattern verified from PR #225). Portal/Gemma4 optional, no penalty without access.

## 1. Push public repo (2 min)
```bash
cd ~/workspace/cortensor/termin-guard
gh repo create jkislew/termin-guard --public --source=. --push
```
(If name taken, pick another and update PR_BODY.md standalone link.)

## 2. Record + upload video (15 min)
Follow VIDEO_SCRIPT.md (2:30). Show: check verdict → pytest 9 passed →
agent run attempt. Upload YouTube (public/unlisted) or Loom, copy link into
PR_BODY.md `[PASTE VIDEO LINK]` and README Demo section.

## 3. Open PR to cortensor/community-projects (5 min)
```bash
gh repo fork cortensor/community-projects --clone --remote
mkdir -p community-projects/apps/termin-guard
rsync -a --exclude .venv --exclude .git --exclude .termin-guard-home \
  --exclude .termin-guard-data --exclude outbox \
  ~/workspace/cortensor/termin-guard/ community-projects/apps/termin-guard/
cd community-projects && git checkout -b hackathon5-termin-guard
git add apps/termin-guard && git commit -m "[Hackathon #5] feat(apps): add termin-guard"
git push -u origin hackathon5-termin-guard
gh pr create --repo cortensor/community-projects \
  --title "[Hackathon #5] feat(apps): add termin-guard (v0.1.0, MIT, openminion==0.1.27)" \
  --body-file ~/workspace/cortensor/termin-guard/PR_BODY.md
```

## 4. DoraHacks BUIDL (5 min)
https://dorahacks.io/hackathon/2418/detail → Submit BUIDL: name TerminGuard,
repo link, PR link, video link, description = PR_BODY.md summary.
Wallet for $COR payout only if asked; never pay any fee.

## Honest status
- Deterministic workflow, tests (9), doctor: verified working.
- Real-model SDK run: BLOCKED by upstream zero-key endpoint alias bug
  (HTTP 400 on system/tool-bearing requests, reproduced with curl; plain chat
  works). Transcript `docs/live-run-1.txt`. Retry the agent command in README
  before recording — if upstream is fixed, film the success; if not, film the
  failure as Building Blocks evidence and say so. With a Cortensor Portal key:
  `--provider cortensor`.
