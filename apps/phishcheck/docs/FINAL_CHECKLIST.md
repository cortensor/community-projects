# Final checklist: before 8:59 AM WAT (07:59 UTC), Sat 19 Dec 2026

## 1. Repo hygiene (PowerShell, in the project folder)
- [ ] `git status`: `.venv`, `.openminion`, `reports`, `__pycache__` are **not** listed (they're in `.gitignore`)
- [ ] No key anywhere: `Select-String -Path *.py,*.md,docs\*,examples\*\* -Pattern "gsk_","AIza","AQ\."` prints nothing
- [ ] `python -m pytest -q` shows **16 passed**
- [ ] `python phishcheck.py samples --offline` shows 3 phishing, 1 likely safe

## 2. GitHub repo `theguynextd0r/phishcheck` (public)
- [ ] Pushed; README renders; the `examples/run-07-groq-all-four/` links open
- [x] Demo video link in README (https://youtu.be/Q9riCLBTen8)

## 3. Demo video (1-5 min)
- [ ] Follows `docs/DEMO_SCRIPT.md`; **no API key visible**
- [ ] Uploaded (YouTube Unlisted or Drive "anyone with link"); the link opens in a private/incognito window

## 4. OpenMinion bonus
- [x] Searched existing issues: #1293, #895, #719, #1130, #1171 cover our main findings
- [x] No duplicate issue filed (see #1293)
- [x] Bonus: not claimed. The bug was already reported upstream as #1293; cross-references are in the docs

## 5. Hackathon PR
- [ ] Repo confirmed on Discord (expected: `cortensor/community-projects`)
- [ ] Folder `apps/phishcheck/` added from branch `dev-theguynextd0r`, PR opened with the body from `docs/SUBMISSION.md` part B
- [ ] All `VIDEO_LINK` / `PR_LINK` placeholders replaced

## 6. DoraHacks
- [ ] "Submit Build" on https://dorahacks.io/hackathon/2418 with the text from `docs/SUBMISSION.md` part A
- [ ] Links: repo, video, hackathon PR, issue, fix PR
- [ ] Submitted **before 8:59 AM WAT**; screenshot of the confirmation saved

## 7. Afterwards
- [ ] Rotate (delete and recreate) the Groq key if it was ever shown anywhere
