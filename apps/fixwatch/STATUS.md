# Status: Fixwatch

**Maintainer:** @Dakshhhhh-ops
**Updated:** 2026-12-16
**Current Version:** v0.1.0
**Status:** Active (Cortensor Hackathon #5 submission)

## Current State

- For each OpenMinion `status:awaiting-release` issue, Fixwatch runs a check script on every released wheel from the reported version to 0.1.27, plus `dev`. Each cell gets 3 runs in a cached uv venv, each run in a fresh temp home with an allowlisted environment and `python -I`. Each issue then gets one verdict: FIXED, REGRESSED_THEN_FIXED, FIXED_IN_WHEEL_REGRESSED_ON_DEV, STILL_REPRODUCES, FIXED_ON_DEV_NOT_IN_WHEEL, FLAKY or INCONCLUSIVE. `first_fixed_in` is given as a range when cells that could not run sit next to the fix.
- Check contract: exit 1 with a line starting `BUG:` means bug. Exit 0 with a line starting `FIXED:` means fixed. Anything else means could not run. 41 of the 53 golden checks also exit 3 on an uncaught crash.
- Built on `openminion==0.1.27`, Python 3.12, Windows 11. 68 open awaiting-release issues fetched on 2026-12-15. 53 have a hand-written golden check (`checks/`, notes in `checks/GOLDEN_NOTES.md`). 15 are listed with a typed reason in `data/golden_skips.json`. 5 of those 15 have fixes in docs, examples or tests only. Title-bug checks for 4 of them (#526, #779, #1005, #1133), and for #478, are kept in `checks/not_in_wheel/`, outside the matrix. 23 checks in `checks_closed/` act as a regression guard: 21 closed fixes still hold on 0.1.27 and dev (`checks_closed/FINDINGS.md`).
- Results: all 53 checked issues FIXED in a released wheel and still labelled (earliest 0.1.12, 41 of them first in 0.1.24 to 0.1.26, none needing 0.1.27), 0 STILL_REPRODUCES, 0 FLAKY or INCONCLUSIVE (`REPORT_GOLDEN.md`, `ACCEPTANCE.md`; Linux CI run 49826767530, 53 checks). Each verdict tests the accepted fix's code path, not the issue title or the maintainer's full checklist (see `STILL_REPRODUCES.md`). For 36 of the 53, no published-package verification of the accepted fix is in the thread yet and the label is not held for another reason; 16 already have one and 7 are held (6 issues are both). `ACCEPTANCE.md` shows which, from `data/thread_evidence.json`.
- The `dev` column records the commit it ran on (`dev_commit`). `--refresh-dev` reinstalls `dev` HEAD and re-runs only the `dev` cells.
- Extractor agent: an OpenMinion `Agent` with two tools. `read_fix` (READ_ONLY) returns the merged fix PRs and the last maintainer comment from `data/fixes.json`. `try_check` is `@tool(dangerous=True)` behind `approval_callback`. Runs on local Ollama `qwen3:8b` with a 12,288-token context (`ollama/Modelfile`, model `qwen3-8b-12k`), `tool_call_strategy: hybrid` and memory off. Issues whose fix PRs touch nothing under `src/` are marked `FIX_NOT_IN_WHEEL` before any model call. Retries are fresh turns that carry the previous script and its real output. A script is accepted only from a recorded run that exited 1 with a `BUG:` line on the reported version. `fixwatch agree` would compare agent checks with the golden ones in `AGREEMENT.md`; no agent check has been proved yet, so that file has not been generated. Extraction needs `gh` or `data/issues_full.json` (gitignored) for the issue bodies. Yield: 0 issues proved so far. Logged in `data/extract_log.json`: #384, #474 and #478 CANNOT_REPRODUCE, #446 NO_RUNNABLE_REPRO. Runs on #612 and #483 were stopped before a verdict when the laptop ran out of disk (traces in `data/traces/`).
- Offline tests: `uv run --extra test pytest -q tests` (no keys, no network). The GitHub Actions workflow runs the tests and the full golden matrix from scratch on Linux. Run 49826767530 completed green on commit f026e8a in 50m20s over all 53 checks, and the committed `results/golden/` and `REPORT_GOLDEN.md` are taken from its artifact. Plain `uv run pytest` fails because pytest is an optional extra; use `--extra test`.
- Also: `fixwatch wheels` (wheel SHA256 per release, `data/wheels.json`), `fixwatch doctor` (`openminion doctor` in all 22 cached venvs, all ok, `data/diagnostics.json`), `fixwatch summarize` (a second agent that drafts `drafts/maintainer_digest.md`; every number is checked against the results, last run ACCEPTED, `data/summarize_log.json`) and `fixwatch site` (dashboard at https://dakshhhhh-ops.github.io/fixwatch/, deployed by `.github/workflows/pages.yml`). The evidence was posted upstream as [openminion/openminion#1217](https://github.com/openminion/openminion/issues/1217).

## Next Steps

- Run `fixwatch extract` over all 68 issues, then `fixwatch agree`, and report how many it proves and how many match the golden verdict on every version.
- Rerun #605 and run #606 in `checks_closed/`, and write the 6 closed-issue checks still missing (#262, #329, #482, #604, #658, #666).
- Re-run the matrix on each new OpenMinion release. Only the new column runs.
- Done on 2026-12-16: the consolidated published-package evidence was posted as [openminion/openminion#1217](https://github.com/openminion/openminion/issues/1217). Next: follow up there, and update it as new releases or thread verifications land.
- Add a Cortensor Portal provider run if a key is granted.

## Known Issues

- The committed results are from Linux CI. Windows runs can differ on checks that touch paths, processes or text encodings; checks now decode subprocess output as UTF-8.
- 5 issues whose accepted fix is in docs, examples or tests only can't be checked from any wheel (`FIX_NOT_IN_WHEEL`).
- Ollama's default context (4096 on a 6 GB GPU) silently truncates the extractor's prompts, and OpenMinion can't set `num_ctx` (openminion#725). Fixwatch uses `ollama/Modelfile` (`num_ctx 12288`). See `BUG_REPORTS.md`.
- The local 8B model times out on long tool-using turns. The Ollama provider's 60 s default and `brain_turn_timeout_seconds: 300` both have to be raised in the agent config (openminion#898, #770).
- Continuing an agent thread with `thread_id=` returned a canned reply on 0.1.27, so feedback uses fresh turns (#804, #870, #1129).
- The Cortensor Portal was not tested (no key).
