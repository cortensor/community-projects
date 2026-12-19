# Release Notes: Fixwatch

## Unreleased (2026-12-17)

- `fixwatch checklist` writes `CHECKLIST_MAP.md` from `data/checklist/<issue>.json`. It maps every golden check to its issue's remaining acceptance checklist and marks each item covered, partial, gap or hold. Totals: 372 items, 35 covered, 126 partial, 200 gap, 11 hold. No issue is fully covered (52 partial, 1 gap). Asked for on openminion/openminion#1217.
- Installed-wheel verification: the runner downloads each released wheel, checks its sha256 against `data/wheels.json`, installs that file and records `installed_sha256` on every run. A mismatch or a missing PyPI hash is an install error. Older cached venvs are verified once on next use. `ACCEPTANCE.md` shows the PyPI hash and whether the installed one matched. CI run 50109072892 re-ran all 53 checks this way; every released-wheel run records its hash and all match PyPI. Asked for on openminion/openminion#1217.

## v0.1.0 (2026-12-16)

- Initial release for Cortensor Hackathon #5, pinned to `openminion==0.1.27`.
- `fixwatch fetch` downloads the open `status:awaiting-release` issues from OpenMinion/openminion with `gh`. It writes `data/issues.json` without bodies, the gitignored `data/issues_full.json` with them, and `data/fixes.json` (merged fix PRs with changed files, plus the last maintainer comment, cached per issue).
- Runner:
  - one cached uv venv per version (`dev` installs the dev branch HEAD; `--refresh-dev` reinstalls it);
  - a fresh temp dir as `HOME`/`TEMP`/`OPENMINION_HOME` per run, with an allowlisted environment and `python -I`;
  - 3 repeats per version, and the whole process tree is killed on timeout;
  - each run is killed after 300 s (exit 124 = could not run);
  - check contract: exit 1 with a line starting `BUG:` = bug, exit 0 with a line starting `FIXED:` = fixed, anything else = could not run.
- Matrix:
  - every release from the issue's reported version to the newest, plus `dev`;
  - results are saved per issue after each version, so a killed run resumes;
  - a check edit (sha256, LF-normalised) resets only that issue, and a new `dev` commit resets only the `dev` cell;
  - `dev_commit` is recorded.
- Verdicts: FIXED, REGRESSED_THEN_FIXED, FIXED_IN_WHEEL_REGRESSED_ON_DEV, STILL_REPRODUCES, FIXED_ON_DEV_NOT_IN_WHEEL, FLAKY and INCONCLUSIVE. FIXED comes with `first_fixed_in` (exact, `<=X`, or a `>A,<=B` range across cells that could not run), and those cells are listed under `gaps`.
- Golden checks:
  - 53 written by hand against the fix the maintainer accepted (23 rewritten after review to test the accepted fix with narrow exception handling), with notes in `checks/GOLDEN_NOTES.md`;
  - 15 issues listed with a typed reason in `data/golden_skips.json`;
  - 5 title-bug checks kept in `checks/not_in_wheel/`, outside the matrix: 4 for docs- or examples-only fixes and #478's unapproved freshness-guard bug.
- Extractor agent: an OpenMinion `Agent` with a per-issue `session_id` and two tools: `read_fix` (READ_ONLY, idempotent; fix PRs and the maintainer's last comment) and `try_check` (`@tool(dangerous=True)` behind `approval_callback`; approvals are keyed by version plus script, and an auto approval never counts as a human one). Issues whose fix PRs change nothing under `src/` get `FIX_NOT_IN_WHEEL` without a model call. Up to 2 fresh feedback turns carry the previous script and its real output. A model-free `decide()` accepts a check only from a recorded run that exited 1 with a `BUG:` line on the reported version. Token, call and duration totals are recorded per issue. Extraction needs `gh` or `data/issues_full.json` for the issue bodies.
- `fixwatch agree` writes `AGREEMENT.md`: agent vs golden verdict and `first_fixed_in` agreement, an outcome table, and the extractor's usage totals. It has not been generated yet, because no agent check has been proved.
- Regression guard: 23 checks for closed bugs in `checks_closed/`. 21 closed fixes still hold on 0.1.27 and dev (`checks_closed/FINDINGS.md`).
- `fixwatch report` writes `REPORT.md` / `REPORT_GOLDEN.md`, with verdict counts, the issue x version matrix and the typed skips. Results whose check script changed since they ran are left out, with a warning. `--source golden` also writes `ACCEPTANCE.md`: one row per FIXED issue with its merged PRs, first wheel and BUG control, grouped by release.
- `STILL_REPRODUCES.md` analyses every check that disagreed with the label: the fix PR, the accepted scope, and what happened to the check.
- A GitHub Actions workflow runs the tests and the full golden matrix from scratch on Linux, and a newer push cancels a run still in progress. Run 50109072892 completed green on commit 2c7f2e6 (golden job 50 min, plus 10 parallel probe jobs), and the committed results are taken from its artifact. It matches the earlier runs 50053945600 and 49826767530 on every verdict.
- `fixwatch wheels` records each release's wheel filename, SHA256 and upload time (`data/wheels.json`). `fixwatch doctor` runs `openminion doctor` in every cached venv (`data/diagnostics.json`). `fixwatch summarize` is a second agent that drafts a maintainer digest with READ_ONLY tools and an approval-gated `write_draft`, and every number in the draft is checked against the results. `fixwatch site` builds a static dashboard, deployed to https://dakshhhhh-ops.github.io/fixwatch/ by a Pages workflow.
