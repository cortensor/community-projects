# Fixwatch

"Is this bug fixed in the version I can install?" Fixwatch answers that for any PyPI package by running a check on every release. An agent built on the OpenMinion SDK can write the check from a GitHub issue, and plain code refuses the check if it doesn't prove the bug.

```
curl -O https://raw.githubusercontent.com/Dakshhhhh-ops/fixwatch/main/examples/click/3071.py
uvx --from git+https://github.com/Dakshhhhh-ops/fixwatch fixwatch scan click 3071.py --since 8.2.0
```

(In Windows PowerShell write `curl.exe`.) It prints one line per release and ends with `click: broke in 8.3.0, fixed in 8.3.1; bug seen on 8.3.0`.

| Package | Issue | Releases run | Broke in | Fixed in |
|---|---|---|---|---|
| click | [#3071](https://github.com/pallets/click/issues/3071): a flag's `default=True` is ignored | 13 | 8.3.0 | 8.3.1 |
| Markdown | [#1694](https://github.com/Python-Markdown/markdown/issues/1694): text after an unclosed `***` disappears | 13 | 3.11.1 | 3.11.4 |
| Markdown | [#1712](https://github.com/Python-Markdown/markdown/issues/1712): a bare `data-toc-label` crashes the toc extension | 13 | 3.11.3 | 3.11.4 |
| marshmallow | [#2915](https://github.com/marshmallow-code/marshmallow/issues/2915): `Constant(required=True)` raises ValueError | 33 | 4.2.2 | 4.2.3 |

These four bugs were reported by users of those packages. The scripts are in [`examples/`](examples) and the stored runs in `examples/results/`. OpenMinion is the largest case so far, with 53 issues checked on every release. [How to use it on your package](#use-it-on-any-pypi-package)

**In short** (Cortensor Hackathon #5, OpenMinion SDK 0.1.27):

- **Runs on Cortensor's own network:** on 19 December the `fixwatch ask` agent ran through the [Cortensor Portal](portal/README.md) (`oss-20b`, 4 model calls, 461.5 s). It called its tool, answered, and plain code ACCEPTED the answer (4 of 6 recorded runs were accepted). At first no agent turn could finish there: long prompts are cut without an error, a typed answer sent as text comes back as a 502, the SDK never sends a failed Portal call again, and it drops its session after 60 s while Portal calls took up to 290 s. [`portal/`](portal/README.md) has the workarounds, the failed runs and every reply the Portal gave.
- **Agent that proves fixes:** `fixwatch extract`, an OpenMinion Agent, wrote check scripts that proved 3 of the 5 issues it was run on (#752, #857, #950). Plain code then confirmed each one: BUG on the reported wheel, FIXED from the fix release onward, and the same verdict as the hand-written check. [Details](#extractor-result-so-far)
- **Awaiting-release fixes checked on real wheels:** 53 of the 68 `status:awaiting-release` issues can be checked from an installed wheel, and all 53 fixes already ship in a released wheel (the other 15 each have a typed reason). Each was checked on every release, with every installed wheel's sha256 matched to PyPI (1,179 runs, Linux CI run [50109072892](https://github.com/Dakshhhhh-ops/fixwatch/actions/runs/50109072892)).
- **SDK bugs:** 37 probes cover the 10 building blocks on every wheel from 0.1.10 to `dev`. Two of the bugs they found were filed and confirmed by the maintainer: [#1258](https://github.com/openminion/openminion/issues/1258) and [#1259](https://github.com/openminion/openminion/issues/1259), each with a fix proposal tested against their test suite. A third, found by hand, was filed and confirmed on 18 December: [#1284](https://github.com/openminion/openminion/issues/1284), `file.search` skips files over 200,000 bytes and reports no match. A [tested fix proposal](https://github.com/openminion/openminion/issues/1284#issuecomment-7846103685) is posted there. Evidence was also added to [#725](https://github.com/openminion/openminion/issues/725), [#1080](https://github.com/openminion/openminion/issues/1080) and [#1217](https://github.com/openminion/openminion/issues/1217), where the maintainer asked for, and got, a checklist map and stricter checks. On 18 December the maintainer inspected the revised #827 check, its CI log and its artifact, and [accepted that bounded evidence](https://github.com/openminion/openminion/issues/1217#issuecomment-7830700148) (that one check, not the other 52, and not closure of the issue).
- **Two agents that decide if an issue can close:** `fixwatch triage` uses typed output, a handoff to a second agent, a continued thread, a skill, memory and a scheduled task in one run. Plain code checks every field before anything is stored. [Details](#triage-can-this-issue-close)
- **Links:** demo video (link added when uploaded) · live dashboard https://dakshhhhh-ops.github.io/fixwatch/ · submission PR [cortensor/community-projects#210](https://github.com/cortensor/community-projects/pull/210)

Fixwatch checks OpenMinion's `status:awaiting-release` issues against the wheels people actually install. Each issue gets a small check script. Fixwatch runs it 3 times on every released `openminion` wheel, from the version the bug was reported against up to 0.1.27, plus the `dev` branch. It records which release first shows the fixed behaviour.

**Result** (Linux CI run [50109072892](https://github.com/Dakshhhhh-ops/fixwatch/actions/runs/50109072892), openminion 0.1.27 and `dev` fb0095b, every released wheel checked against its PyPI sha256 before install): 68 issues were open under `status:awaiting-release` on 2026-12-15. 53 of them can be checked from an installed wheel, and for all 53 the fix the label tracks already shows in a released wheel. 41 first show it in 0.1.24, 0.1.25 or 0.1.26, and none needed 0.1.27. So these issues are waiting on acceptance, not on a release. Each FIXED verdict rests on the same check giving BUG on an older release (the control) and FIXED on every later release and on `dev`, 3 runs per cell. No check still reports BUG on 0.1.27, but a check tests the accepted fix, and for 5 of the 53 (#478, #639, #678, #790, #968) that is narrower than the title. For #478 the label tracks a narrower fix (#796), and the title bug still reproduces. For #639 the label tracks #794, and the replay and failure-attribution scope in the title was ruled unapproved (see [STILL_REPRODUCES.md](STILL_REPRODUCES.md)). The other 15 issues can't be checked from a wheel, and each has a typed reason.

For 36 of the 53, no published-package verification of the accepted fix is in the issue thread yet and the label is not held for another reason, so the per-wheel evidence here is new for them. 16 already have one, and 7 are held open for other reasons (a wider checklist, a separate race, or a closure pass). 6 issues are in both of those groups. An open label is often kept on purpose and does not by itself mean the label is stale. [ACCEPTANCE.md](ACCEPTANCE.md) has one row per fixed issue with its accepted fix, its control and what the thread already shows. All 53 stay in the evidence set.

FIXED is not the same as "ready to close". A FIXED verdict says the accepted fix's code path behaves on that wheel. [CHECKLIST_MAP.md](CHECKLIST_MAP.md) maps every check to what its issue's thread still asks for: of 372 checklist items, the checks cover 35, cover 126 in part, miss 200, and 11 are held in the thread. No issue is fully covered by its check. The upstream maintainer asked for this mapping on [#1217](https://github.com/openminion/openminion/issues/1217) and keeps the issue-by-issue decision.

## Use it on any PyPI package

You need [uv](https://docs.astral.sh/uv/). You don't need to clone this repository.

**With your own script, no model.** The script imports the package, prints `BUG: ...` and exits 1 when the bug shows, or prints `FIXED: ...` and exits 0. Anything else counts as "no answer", and the last line of the output names those releases.

```
uvx --from git+https://github.com/Dakshhhhh-ops/fixwatch fixwatch scan Markdown check.py --module markdown --since 3.8
```

Each release gets its own venv. uv refuses a file whose sha256 is not one PyPI lists for that release, and dependencies resolve as of two days after the newest release. Every release is run, so a bug that was fixed and came back shows up. Without `--since` it runs the newest 30 final releases.

**From a GitHub issue, with the agent.** This needs a model profile (see [Extractor setup](#extractor-setup-local-ollama)).

```
uvx --from git+https://github.com/Dakshhhhh-ops/fixwatch fixwatch issue marshmallow https://github.com/marshmallow-code/marshmallow/issues/2915 --since 3.20.0
```

An OpenMinion Agent reads the issue through a READ_ONLY tool and tests its script through `try_check`, a `dangerous=True` tool that asks you before each run. The same accept rule as for OpenMinion then applies: BUG on the reported release, FIXED on the newest one, and BUG again when the old release carries the new version number. Only an accepted script is run on every release.

**What the agent managed.** With `gpt-4.1-mini` on these four issues, the gate accepted two of its scripts (Markdown #1712 and marshmallow #2915). Both gave the same answer as the hand-written check on every release. It refused the other two: the #1694 script looked for the wrong text and said BUG on the fixed release too, and none of the #3071 scripts showed the bug. Marshmallow took four runs while I fixed the agent: the first was accepted, then in one the model tested a bug it had made up, and in one the SDK turned its correction down. `try_check` now runs nothing until the issue has been read. The last record per issue is in `examples/agent/`.

**In CI.** The same scan is a GitHub Action. With `fail-on-bug` the job fails while the newest release still has the bug, so you find out when a fix reaches PyPI, or when it regresses.

```yaml
- uses: actions/checkout@v4
- uses: Dakshhhhh-ops/fixwatch@main
  with:
    package: click
    check: checks/flag_default.py
    since: 8.2.0
    fail-on-bug: true
```

[`any-package.yml`](.github/workflows/any-package.yml) runs the four examples through this action on Linux, Windows and macOS and compares every release with the stored run.

Limits: final releases only (no pre-releases), Python 3.12, and the package must install there. The scripts are not sandboxed, so read them first. The agent path can't accept a check for a bug that is still open in the newest release, because there is no fixed release to test against; use `scan` for those. The steps that read OpenMinion's labels, fix PRs and checklists (`fetch`, `triage`, `checklist`) are for OpenMinion only.

## What works and what is broken in the SDK

Separately from the issue checks, 37 probes in `probes/` test one behaviour each across the 10 building blocks (agent, models, tools, permissions, sessions, memory, skills, tasks, delegation, diagnostics) on every wheel from 0.1.10 to 0.1.27 plus `dev`, 2 runs per cell, with a scripted offline provider. In Linux CI run [50109072892](https://github.com/Dakshhhhh-ops/fixwatch/actions/runs/50109072892), 33 of the 36 probes that existed then pass on 0.1.27 and none regressed. Three fail on every release and on `dev`: a subagent loses its parent's agent profile ([#949](https://github.com/openminion/openminion/issues/949)), a provider that raises the public `ProviderError` loses its error code and is retried 9 times ([#1259](https://github.com/openminion/openminion/issues/1259)), and `capability_report()` marks the provider serving turns as disabled ([#1258](https://github.com/openminion/openminion/issues/1258)); the maintainer confirmed both. A 37th probe, added later and run in CI run 50348097686, shows an HTTP 413 "request too large" retried 9 times as transient on every wheel from 0.1.18 to `dev` (already tracked upstream as [#1074](https://github.com/openminion/openminion/issues/1074)). Fixes show up along the way, for example scheduled tasks listed correctly from 0.1.15, positional-only tool arguments from 0.1.18 and typed handoff output from 0.1.21. Per-release table: [BLOCKS_MATRIX.md](BLOCKS_MATRIX.md). Per-block summary, workarounds and how to reproduce: [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md).

Built with the OpenMinion Python SDK (`openminion==0.1.27`) for Cortensor Hackathon #5.

Live dashboard: https://dakshhhhh-ops.github.io/fixwatch/ (built from the committed results by `fixwatch site` and deployed by `.github/workflows/pages.yml`). The per-wheel evidence was posted upstream as one consolidated note, [openminion/openminion#1217](https://github.com/openminion/openminion/issues/1217).

## The problem

OpenMinion applies `status:awaiting-release` when a fix is merged to `dev`. The issue stays open until the fix is accepted from a published package. On 2026-12-15, 68 issues were open under that label:

https://github.com/openminion/openminion/issues?q=label%3Astatus%3Aawaiting-release

The list doesn't tell you which fixes have already reached a wheel, which release they arrived in, which are on `dev` only, and which still reproduce. Fixwatch gathers per-wheel evidence for that acceptance. Closing an issue stays the maintainer's decision.

The title is not always what the label tracks. For 9 of the 68 issues (#478, #526, #639, #678, #779, #790, #968, #1005, #1133), the fix the maintainer accepted is narrower than the issue title, or it lives only in `docs/` or `examples/`. #1054's fix is also docs and tests only. Neither folder ships in the wheel or the sdist. See [STILL_REPRODUCES.md](STILL_REPRODUCES.md).

## Why this matters for Cortensor

The agent has run on Cortensor's network, and anyone with a Portal key can repeat it: [`portal/README.md`](portal/README.md) has the steps. The same folder tells other builders what stops an OpenMinion agent on the Portal today and how to get past it. The small relay there (`portal/relay.py`) works for any OpenMinion app.

Fixwatch is an OpenMinion SDK app that people outside the project have a reason to run: anyone who maintains or depends on a Python package can use it. It is also a working example of the SDK's approval callback, since the agent writes code and nothing it writes runs without a yes.

The OpenMinion SDK is Cortensor's agent stack, and builders install it from PyPI. While a fixed issue keeps its `status:awaiting-release` label, a user reading the tracker can't tell whether the wheel they already have contains the fix. Fixwatch answers that per issue with the first release that shows the fix and an older release that still shows the bug. Maintainers can use the same evidence when they decide whether to close an issue.

## Results

From Linux CI run 50109072892 on commit 2c7f2e6: 53 checks x 3 repeats on every release from each issue's reported version to 0.1.27, plus `dev` fb0095b (`dev_commit` in each `results/golden/<issue>.json`). All 1,179 runs on released wheels record `installed_sha256`, and every one matches PyPI. The earlier runs, 50053945600 on d9ae7d9 and 49826767530 on f026e8a, gave the same verdict and first-fixed release for all 53.

| Verdict | Issues |
|---|---|
| FIXED in a released wheel, still labelled awaiting-release | 53 |
| STILL_REPRODUCES on 0.1.27 and `dev` | 0 |
| FLAKY or INCONCLUSIVE | 0 |
| Not checkable from a wheel, typed reason | 15 |

53 of 53 is the expected shape, not a sign of easy checks: the label is applied when a fix merges to `dev`, so most labelled fixes have since shipped. What Fixwatch adds is which wheel each one arrived in, and a BUG control on the wheel before it.

First fixed in: 0.1.12 (1), 0.1.17 (1), 0.1.18 (3), 0.1.21 (1), 0.1.22 (1), 0.1.23 (5), 0.1.24 (19), 0.1.25 (15), 0.1.26 (7). None needed 0.1.27.

Some rows:

- #474 first fixed in 0.1.25. The sync half was fixed earlier, but the async half waited on #833.
- #612 first fixed in 0.1.25. #614 was judged incomplete.
- #868 first fixed in 0.1.26. Its check can't run on the reported 0.1.24 (`n/a` in the report), because the code under test arrived later, so its control is the BUG on 0.1.25. The check forces a peer write into both the entry and the cleanup window, and both give BUG on 0.1.25.
- #678 first fixed in 0.1.21. The gate in the title stays unwired on purpose. The check tests the accepted fixes, #690 and #723.
- #478 first fixed in 0.1.24, via #796, the fix the label tracks. The freshness-guard bug in the title was never approved and still reproduces on 0.1.27 and `dev`. Its check is kept in `checks/not_in_wheel/478.py`, outside the matrix ([STILL_REPRODUCES.md](STILL_REPRODUCES.md)).

Testing the accepted fix rather than the first draft moved four first-fixed releases later: #474 and #612 to 0.1.25, #483 and #484 to 0.1.24.

[ACCEPTANCE.md](ACCEPTANCE.md) lists each FIXED issue with its accepted fix, the first wheel that shows it, the releases that still give BUG, and any published-package verification already posted in the thread, grouped by release. Each check tests the accepted fix's code path, not the maintainer's full acceptance checklist.

[CHECKLIST_MAP.md](CHECKLIST_MAP.md) shows how far each check reaches into that checklist. Across the 53 issues there are 372 remaining items: 35 covered, 126 partial, 200 gap and 11 hold. 52 issues come out partial and one (#564) is a gap: its check scans migration SQL, and nothing on the maintainer's list is exercised. Most gaps are items a scripted check can't show: a real model run, another OS, a live service or daemon. Many partial items are partial because the check calls a private function directly or stubs the parts around it. The checks use scripted or stub providers, so none of this is real-model evidence. Two checks are honest about it in their own output: the accepted FIXED runs for #474 and #612 still end with `closure judgment unavailable; turn marked unverified and stopped` (see [BUG_REPORTS.md](BUG_REPORTS.md) report 6), so the handler ran once, but the turn is not a clean completed answer. The maintainer named three checks as narrower than closure: #474 for that reason, #478 because it tests #796's policy-event correction rather than the freshness behaviour in the title, and #769 because it checks that no unused browser directory is created on Linux, not native Windows path handling.

Full matrix: [REPORT_GOLDEN.md](REPORT_GOLDEN.md). Every run's exit code, duration, output tail and output hash is in `results/golden/<issue>.json`, along with the check script's hash and the `dev` commit it ran against.

## Run it

You need [uv](https://docs.astral.sh/uv/) and git. You don't need an API key or a model. `uv run` builds the project venv on first use, so there is nothing to activate. Every command below works as written in Windows PowerShell and in a Linux or macOS shell.

```
git clone https://github.com/Dakshhhhh-ops/fixwatch
cd fixwatch
uv run --extra test pytest -q tests
uv run fixwatch report --source golden
```

Use `--extra test`: plain `uv run pytest` fails with `Failed to spawn: pytest`, because pytest is an optional extra. The 141 tests run offline (no network, no model) in about 15 s. `report` rebuilds `REPORT_GOLDEN.md` and `ACCEPTANCE.md` from the committed runs. A stored result whose check script has changed since it ran is left out, and `report` prints a warning with the count.

### Check our results yourself, no key

```
uv run fixwatch verify                 # about 2 to 3 minutes on a cold cache
uv run fixwatch triage --replay        # a few seconds
uv run fixwatch gate tests/cheats/version_only.py --version 0.1.25
```

- `verify` re-runs one issue's check on the last wheel that had the bug, the first wheel with the fix, and the newest wheel. It compares each answer and each installed wheel's hash with the committed result, and changes no files. The default is #612; `--issue N` takes any of the 53. It ends with `VERIFIED` (exit 0) or `MISMATCH` (exit 1).
- `triage --replay` takes every saved run of the two agents and puts it through the same checks as a live run. Each run must get its recorded status again, and the same run with the opposite decision must be rejected. It replays the agents' saved answers; it does not call a model again.
- `gate` shows the extractor's accept rule refusing a fake check. It asks before it runs the script.

**The full run has been reproduced.** On 18 December 2026, Linux CI run [50348097686](https://github.com/Dakshhhhh-ops/fixwatch/actions/runs/50348097686) started from empty environments on commit b260e40, with the pins below. It gave the same outcome as the committed run 50109072892 in all 446 issue-check cells (53 checks), and the same outcome in all 703 probe cells (37 probes). Every released-wheel run matched its PyPI sha256. The same job passed `verify`, the replay of the triage runs saved by then, and the extractor gate. It took 54 minutes.

### What is pinned

- OpenMinion wheels: by PyPI sha256 (`data/wheels.json`).
- Their dependencies: resolved as of the date in `data/pins.json` (`uv --exclude-newer`), so a later install gets the same versions.
- `dev`: the commit in `data/pins.json`. `--refresh-dev` uses the branch HEAD with today's dependencies instead.
- Fixwatch itself: `uv.lock`, which CI installs with `--locked`.
- Not pinned: the Python 3.12 patch release, the operating system, and what a live model answers.

### Full golden matrix

```
uv run fixwatch matrix --source golden
```

This runs 53 checks x (reported version .. 0.1.27, plus `dev`) x 3 repeats. The last Linux CI run (all 53 checks, 3 repeats) took 50 minutes. Allow several hours on Windows. Each run is killed after 300 s (exit 124, counted as could not run). Nothing prints until the first version of the first issue finishes. Results are saved after every version, so if you stop it, the next run resumes. Useful flags:

- `--issue N` runs one issue.
- `--versions 0.1.26,0.1.27,dev` limits the columns.
- `--repeats 1` runs once per cell.
- `--refresh-dev` installs `dev` from the branch HEAD instead of the pinned commit and re-runs only the `dev` cells.

Venvs are cached in `~/.cache/fixwatch/venvs/<version>`. Set `FIXWATCH_CACHE` to put them somewhere else, for example a throwaway folder.

`uv run fixwatch fetch` needs `gh`. It writes `data/issues.json` (number, title, labels, dates, author; no bodies), the gitignored `data/issues_full.json` (the same issues with their bodies, which are third-party text) and `data/fixes.json` (for each issue, the merged fix PRs that cross-reference it, with their changed files, and the last maintainer comment). A cached `fixes.json` entry is looked up again only when the issue has changed since. Once you run it, the counts above stop matching. A check whose issue has since closed is skipped unless you pass `--versions`.

### Other commands

- `uv run fixwatch wheels` records each release's `py3-none-any` wheel filename, SHA256 and upload time from the PyPI JSON API in `data/wheels.json`. `report` uses it for the Wheels tested table and the first-wheel hashes in `ACCEPTANCE.md`, and the runner checks every downloaded wheel against it (see Isolation).
- `uv run fixwatch checklist` writes `CHECKLIST_MAP.md` from `data/checklist/<issue>.json`: each issue's remaining checklist from its thread, and whether the check covers each item, partly covers it, misses it, or the thread holds it.
- `uv run fixwatch site` writes a static dashboard of the golden results to `site/index.html` (gitignored). The `pages` workflow builds it on every push to `main` that touches `results/`, `data/` or `fixwatch/site.py` and publishes it at https://dakshhhhh-ops.github.io/fixwatch/.
- `uv run fixwatch doctor` runs `openminion doctor` once in each cached venv and writes a compact result (status, counts, checks that are not ok, home paths scrubbed) to `data/diagnostics.json`. All 22 venvs (0.1.4 to 0.1.27 and `dev`) report `ok` with 0 fails.
- `uv run fixwatch summarize` is a second OpenMinion agent. It reads the stored results with READ_ONLY tools (`read_result`, `list_issues`, 12 issues per page) and writes `drafts/maintainer_digest.md` with `write_draft`, a `dangerous=True` tool behind the same approval gate (`--auto-approve` is logged as auto). Fixwatch then checks every issue, version and PR number in the draft against the results and rejects the draft on any mismatch. The run in `data/summarize_log.json` was ACCEPTED: 36 issues, 9 LLM calls, 39,961 input tokens, 21 minutes on local `qwen3:8b`. That run used `--auto-approve`, so its one approval is logged as `auto`. It needs the same Ollama setup as the extractor.
- `uv run fixwatch triage --issue 384` asks two OpenMinion agents whether an issue can close, and `--recall` reads the stored answer back in a new session. See [Triage](#triage-can-this-issue-close).
- `uv run fixwatch matrix --source blocks` runs the building-block probes in `probes/` (one script per behaviour, offline, with a scripted echo provider instead of a model) on every release from 0.1.10 plus `dev`, and stores the cells in `results/blocks/`. `--issue` takes a probe id here, for example `--issue models__custom_provider_error_code_kept`. `uv run fixwatch report --source blocks` writes `BLOCKS_MATRIX.md`. A probe prints `FIXED:` or `BUG:` like a check, and the report shows these as PASS and FAIL.

## How it works

**Check contract.** Every check script decides with one rule, enforced in `fixwatch/runner.py`:

| Run result | Counts as |
|---|---|
| exit 1 and a line that starts with `BUG:` | the reported bug is present |
| exit 0 and a line that starts with `FIXED:` | the fixed behaviour is observed |
| anything else: crash, timeout, missing marker, exit 3 | could not run (`err`) |

A Python crash also exits 1, which is why the marker is required. An unmarked exit 1 never counts as BUG. The marker has to start the line, so `DEBUG:` doesn't count as `BUG:` and `UNFIXED:` doesn't count as `FIXED:`. 41 of the 53 golden checks also set `sys.excepthook` to exit 3, so an import error on an old version reads as "could not run". In the others, a crash exits 1 with no `BUG:` line and is counted the same way.

**Cells.** A cell is one check on one version, run 3 times. All 3 FIXED gives `ok`, all 3 BUG gives `BUG`, a FIXED/BUG mix gives `~` (flaky), and any run that could not run gives `err`.

**Isolation.** Each version gets its own cached uv venv. `dev` is installed from the pinned commit (see [What is pinned](#what-is-pinned)), and its commit is recorded from the wheel's `direct_url.json`. Each run happens in a fresh temporary directory, which also serves as `HOME`, `TEMP` and `OPENMINION_HOME`. The environment is allowlisted: `PATH` and a few OS variables, with no tokens, no `OPENMINION_*` and no `PYTHON*`. Runs use `python -I`, so user site-packages and the script's directory are not on the import path. A run that hits the timeout has its whole process tree killed.

Released wheels are installed from a verified file. The runner downloads the release's wheel, checks its sha256 against the PyPI hash in `data/wheels.json`, installs that exact file and records the hash with every run as `installed_sha256`. A mismatch, or a release with no PyPI hash, is an install error and never becomes evidence. A PyPI hash on its own only says what PyPI serves, not what a given run installed, which is why the hash is recorded per run. `dev` has no PyPI hash and records `dev_commit` instead. The committed results come from CI run 50109072892: all 1,179 released-wheel runs record `installed_sha256`, and all match PyPI.

**Resume and re-runs.** Results are stored per issue, keyed by the check script's sha256 (with line endings normalised, so a Windows checkout matches). A stored cell is kept until the script changes. If the script changes, that issue's cells are discarded and run again. When `dev` moves to a new commit, only the `dev` cell is re-run. A new release only adds its own column.

**Reported version.** This is the newest PyPI release uploaded before the issue was opened (`releases.json`). It is inferred from the date, not taken from what the reporter had installed. A golden check must give BUG there, which is the negative control for every FIXED verdict. The one exception is #868: its code under test arrived after the reported 0.1.24, so the check exits 3 there and its control is the BUG on 0.1.25.

**Accepted-fix scoping.** A check tests the fix the label tracks, not always the bug in the title. Golden checks are written against the fix PR and the maintainer's last scope comment. In #790, for example, the 1200-character cap was kept on purpose, and the accepted fix was the truncation facts added to the tool message. The check tests for those facts. Where the accepted fix is docs-only, no wheel can show it, so the issue is listed with a typed reason instead of being checked (see below).

## Checks

- Golden checks, `checks/*.py` (53): written by hand from the issue, the fix PR and the maintainer's comments. Each one was run on the reported version (BUG, except #868, see above) and on 0.1.27. [checks/GOLDEN_NOTES.md](checks/GOLDEN_NOTES.md) gives each check's exit codes, a confidence level, and what it does not cover.
- Not in the matrix, `data/golden_skips.json` (15 issues), each with a typed reason:

  | Reason | Issues | Meaning |
  |---|---|---|
  | `NOT_IN_WHEEL` | 7 | the bug is in repo files, CI or docs that the wheel doesn't contain |
  | `FIX_NOT_IN_WHEEL` | 5 | the accepted fix is docs, examples or tests only (#526, #779, #1005, #1054, #1133) |
  | `NEEDS_SERVICE` | 1 | needs a live PostgreSQL database |
  | `NEEDS_MODEL` | 1 | needs a provider that makes a real tool call |
  | `FLAKY_UPSTREAM` | 1 | a race that reproduces in about half of runs |

  For #526, #779, #1005 and #1133, the first-draft check tested the title bug. That check is kept in `checks/not_in_wheel/` for reference and stays out of the matrix, because the behaviour it looks for was ruled out of scope by the maintainer. The same folder holds #478's title-bug check: the label tracks #796, which `checks/478.py` tests.
- Agent checks: `fixwatch extract` saves a proved check as `checks/agent/<issue>.py`, judged by the same runner and contract, and `fixwatch agree` writes the comparison with the golden checks to `AGREEMENT.md`. Four agent checks exist (#752, #766, #857, #950, written on `gpt-4.1-mini`); on Linux all four match the golden verdict on every version, on Windows three do (see the extractor result below).
- Regression guard, `checks_closed/*.py` (23): one check per closed `bug` issue, each written from its fix PR's tests. Each was run once per cell on the last release before the fix, the first release after it, 0.1.27 and dev. 21 closed fixes still hold on 0.1.27 and dev. #605 needs a rerun (its 0.1.27 cell failed with a full disk) and #606 has not been run. Not part of `fixwatch matrix`. Details: [checks_closed/FINDINGS.md](checks_closed/FINDINGS.md).

Some golden checks call private functions (`_coerce_output`, `_register_tools_for_run`, `_direct_tool_request_name`, ...) or stub a missing dependency (#663 stubs web3). If a later release renames those, the check gives "could not run", not BUG.

## Verdicts

`fixwatch/verdict.py` computes one verdict per issue from the row of cells. It is a pure function with no I/O.

| Verdict | Meaning |
|---|---|
| `FIXED` | The latest wheel shows the behaviour the check tests. `first_fixed_in` is where the final unbroken fixed streak starts. `<=X` means the bug never reproduced on any tested version. `>A,<=B` means the cells between the last BUG (A) and the first FIXED (B) could not run, so the fix landed somewhere in that range. Any such cells are listed under `gaps`. This is evidence for the published-package acceptance the label waits on. Closing the issue is the maintainer's call. |
| `REGRESSED_THEN_FIXED` | It was fixed, broke again in a later release, and is fixed on the latest wheel. Both versions are recorded. |
| `FIXED_IN_WHEEL_REGRESSED_ON_DEV` | The latest wheel is fixed, but `dev` shows the bug again. |
| `STILL_REPRODUCES` | The bug is present on the latest wheel, and `dev` does not show the fix (BUG, could not run, or not run). |
| `FIXED_ON_DEV_NOT_IN_WHEEL` | The bug is present on the latest wheel and fixed on `dev`. The fix has not shipped yet. |
| `FLAKY` | The 3 runs on the latest wheel disagreed. |
| `INCONCLUSIVE` | The check could not run on the latest wheel, or no released version ran. |

## OpenMinion SDK workflow: the extractor

`fixwatch extract` uses an OpenMinion agent to write a check for an issue, and accepts it only on recorded evidence.

```
 data/issues.json + issue body (data/issues_full.json, else gh) + data/fixes.json
       |
       v  every merged fix PR changes only files outside src/?  -> FIX_NOT_IN_WHEEL (no model call)
       v  one issue (trimmed: summary, repro, expected, actual; fix proposals dropped)
 +-------------------------------------------------------------+
 | Agent(instructions, tools=[read_fix, try_check],            |
 |       session_id="fixwatch-extract-<issue>")                |
 |                                                             |
 |   model calls read_fix() first -> merged fix PRs (title,    |
 |     files) + last maintainer comment                        |
 |   model writes script ---> try_check(code, version)         |
 |                              @tool(dangerous=True)          |
 |                                    |                        |
 |                                    v                        |
 |                     approval_callback(tool, args, id)       |
 |                       sha256(version + code) approved       |
 |                       before? -> run (an --auto-approve     |
 |                       entry never counts for a human prompt)|
 |                       else show script, ask y/N             |
 |                                    |                        |
 |                                    v                        |
 |                     runner.run_once(script, version,        |
 |                                     timeout=90)             |
 |                     same isolation as the matrix            |
 |                                    |                        |
 |             exit code, stdout, stderr appended to log       |
 |                                    |                        |
 |   not proven? up to 2 fresh turns that carry the previous   |
 |   script and its real output ("your check exited 0 on X")   |
 +-------------------------------------------------------------+
       |
       v
 decide(issue, version, log, reply)      pure function, no model
   three logged runs of the same script                            -> READY, script saved
     BUG on the reported version, FIXED on a newer one, and BUG again
     on the reported wheel relabelled as the newer version
   reply says "REFUSE NEEDS_SECRET|NEEDS_SERVICE|NO_RUNNABLE_REPRO" -> typed refusal
   ran, never proven                                               -> CANNOT_REPRODUCE
   never ran a check                                               -> NO_RUNNABLE_REPRO
   every fix PR outside src/ (checked before the agent runs)       -> FIX_NOT_IN_WHEEL
       |
       v
 fixwatch matrix --source agent -> results/agent/<issue>.json -> verdict() -> REPORT.md
 fixwatch agree -> AGREEMENT.md (agent vs golden verdicts, usage totals)
```

- The feedback turns are fresh `agent.run_stream` calls, not `thread_id=` follow-ups. On 0.1.27, continuing the thread returned a canned "could not safely update the task conditions" reply (see [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md)).
- What the model says about its own script is never used.
- A check that only reads the version number is refused. Until 18 December the gate only required BUG on the reported version, so a script that only compared version numbers passed it. Now Fixwatch copies the reported wheel's venv, changes its folder name, package metadata and `__version__` to the newer version, and runs the script there. The code is still the old code, so an honest check still says BUG. A script that reads the label says FIXED and is refused. The script must also import openminion or start `python -m openminion`.
- You can try the gate without a model: `uv run fixwatch gate tests/cheats/version_only.py --version 0.1.25`. The four scripts in `tests/cheats/` are all refused.
- The gate has a limit. A script that looks for a new function name or reads the package's source files would still pass, because those really differ between the two wheels. So would one written to detect the relabelled copy itself, for example by hashing its files; the copy's folder path looks like a normal install, so the path alone doesn't give it away. The comparison with the hand-written checks (`fixwatch agree`) and a human reader are the defence against that.
- Sometimes the model pastes the script into its reply instead of calling `try_check`. In that case Fixwatch runs that script through the same approval gate and records it with `by: fixwatch`. This works around the model not calling the tool. It is not SDK behaviour.
- Approvals are stored in `.fixwatch/approved.json`, keyed by the sha256 of the version plus the script, so you aren't asked again about the same script on the same version. An entry written under `--auto-approve` never stands in for a human approval.
- Token, call and duration counts come from each `agent.run_stream` result's `stats`. They are saved per issue in `data/extract_log.json`, and `fixwatch agree` sums them in `AGREEMENT.md`.
- A `ProviderError` ends the issue with whatever the log holds.

### Extractor result so far

On OpenAI `gpt-4.1-mini` (2026-12-17), the extractor proved 3 of the 5 issues it was run on. These runs used the author's own OpenAI key with a $1 cap ($0.076 spent in total: the issues in the table below plus a smoke test and two runs cut off by a session restart). The free Groq tier was tried first and refused every request: OpenMinion's first request is about 9.2k tokens, which is over the free tier's 8,000 tokens-per-minute cap (see the `models__oversized_request_not_retried` probe). Local `qwen3:8b` stays the default and needs no key. A proved issue is one where plain code confirms the agent's check: `fixwatch matrix --source agent` (3 runs per cell) gives BUG on the reported wheel and FIXED from the fix onward, and `fixwatch agree` matches the golden verdict and `first_fixed_in` on every version.

| issue | agent result | matrix (agent check) | agrees with golden | LLM calls | input / output tokens | cost | wall time |
|---|---|---|---|---|---|---|---|
| #752 | READY, exit 1 on 0.1.21 | BUG to 0.1.22, FIXED from 0.1.23 | yes | 6 | 27,030 / 1,426 | $0.011 | 47 s |
| #857 | READY, exit 1 on 0.1.24 | BUG on 0.1.24, FIXED from 0.1.25 | yes | 6 | 21,146 / 1,411 | $0.010 | 46 s |
| #950 | READY after 2 feedback turns | BUG to 0.1.25, FIXED from 0.1.26 | yes | 14 | 56,246 / 4,008 | $0.027 | 109 s |
| #766 | READY, exit 1 on 0.1.22 | Linux: BUG on 0.1.22, FIXED from 0.1.23. Windows: ERROR from 0.1.23 | Linux only | 7 | 31,818 / 1,911 | $0.014 | 82 s |
| #474 | NO_RUNNABLE_REPRO | not run | - | 2 | 4,615 / 724 | $0.003 | 50 s |

We count #766 as not proved, because its check works on Linux only. On Windows it prints FIXED on every later wheel, then exits 1 because Windows can't delete its temporary directory while the SQLite file it opened is still in use. The accept rule at the time only needed exit 1 on the reported version, so the check was accepted; the Windows matrix then showed it can't give FIXED there. The committed agent results come from Linux CI run 50348097686, where it does, so `agree` shows 4 of 4. The stricter gate of 18 December, replayed on Windows on the four saved scripts without a model, accepts #752, #857 and #950 and refuses #766. On #474 the SDK answered both a fresh session and a fresh `OPENMINION_HOME` with its canned "could not safely update the task conditions" reply before any tool call. The same reply ended a #950 run whose session had been cut off partway; #950 was then re-run in a fresh home. All OpenAI calls in this run, including those failed attempts and one smoke call, came to 41 LLM calls, 162,807 input tokens (29,184 cached) and 12,001 output tokens, about $0.08. Agent results are in `results/agent/`, the comparison in `AGREEMENT.md`.

Earlier, on a 16 GB laptop with a 6 GB GPU and local `qwen3:8b` (12k context), the extractor proved 0 issues. That log is kept in `data/extract_log.ollama.json` and `data/refusals.ollama.json`: #384, #474 and #478 CANNOT_REPRODUCE and #446 NO_RUNNABLE_REPRO. Runs on #612 and #483 were stopped before a verdict when Ollama's memory use pushed the pagefile until the disk was nearly full; their traces are in `data/traces/`.

Every script failed while setting itself up. The #384 repro needs a scripted model server that the issue body doesn't include. On #612 and #483 the model invented names (a standard-library type that doesn't exist, openminion classes that don't exist) and kept them after it was shown the real error. The accept rule held: no script was accepted, because none showed the bug on the reported version. The three CANNOT_REPRODUCE issues took 16 to 39 model calls, 80,763 to 114,324 input tokens and 12.8 to 17.6 minutes each. #446 stopped after 3 calls, 7,238 input tokens and 2.3 minutes without running a check.

### Extractor setup (local Ollama)

Extraction needs the issue bodies, which are not committed. Run `uv run fixwatch fetch` first (needs `gh`), or have `gh` logged in so `extract` can fetch each body.

```
ollama pull qwen3:8b
ollama create qwen3-8b-12k -f ollama/Modelfile
uv run openminion setup --provider ollama --model qwen3-8b-12k --no-chat
```

`ollama/Modelfile` is `qwen3:8b` with `num_ctx 12288`. Without it, Ollama picks its default context from VRAM (4096 on a 6 GB GPU) and silently cuts longer prompts. OpenMinion can't set `num_ctx` itself (openminion#725). See [BUG_REPORTS.md](BUG_REPORTS.md).

`setup` writes to `~/.openminion` by default. To leave an existing setup alone, set `OPENMINION_HOME` to a new folder first (`export OPENMINION_HOME=$PWD/.omhome`, or `$env:OPENMINION_HOME="$PWD\.omhome"` in PowerShell).

On a local model, two timeouts must be raised in the `agents.json` that `openminion setup` writes. Without this, the first run ends with `ProviderError TIMEOUT`:

- `provider_config_overrides.timeout_seconds`: `600`. The Ollama default is 60 s (openminion#898).
- `brain_turn_timeout_seconds`: `1200`. The default of 300 s is not extended by `Agent.run(timeout_seconds=...)` (openminion#770).

Two more settings in the same file:

- `providers.ollama.tool_call_strategy`: `"hybrid"`. The default `"fallback"` sends no native `tools` payload, so the model sees tool names and descriptions but not their argument schemas.
- `runtime.memory_enabled`: `false`. With memory on, the SDK writes a critique after each turn and feeds it into later turns, so notes from one issue show up in the prompt for the next.

Set `providers.ollama.model` and the `ollama` entry under `agents.openminion.model_connections` to `qwen3-8b-12k`.

Then:

```
uv run fixwatch extract --issue 474
uv run fixwatch matrix --source agent --issue 474   # only if extract printed READY
uv run fixwatch report
uv run fixwatch agree
```

`agree` writes `AGREEMENT.md`: verdict and `first_fixed_in` agreement on the issues that have both an agent and a golden result, what each side did with every issue, and the extractor's usage totals.

`extract` without `--issue` walks every issue and resumes where it stopped.

**The approval gate is not a sandbox.** The prompt shows you each script before it runs. Every run (extractor or matrix) gets an allowlisted environment, `python -I` and a fresh temporary home, so it sees no tokens and no existing OpenMinion state. The code still has full network and filesystem access as your user. Scripts come from public issue text. Run untrusted batches, and anything with `--auto-approve`, inside a VM or a container.

## Triage: can this issue close?

`fixwatch triage --issue N` is the second SDK workflow. A FIXED verdict does not mean an issue can close, because the thread usually still asks for more. Triage reads both facts, gives a decision, and remembers it. The agents propose. Plain code compares every field with the stored results and stops the run on the first mismatch.

```
turn 1  lead: read_result(N), read_checklist(N)          READ_ONLY tools
          | Handoff
          v
        auditor: no tools, output_type=Audit             typed reply, every field checked
turn 2  same thread, no tools: KEEP_OPEN or CAN_CLOSE    compared with the closure rule
        plus a one-line note                             every version and PR number checked
turn 3  memory.write(note)                               approval: key and content must match the facts
        task.schedule(every 168 hours)                   approval: schedule and issue number must match
recall  new session, memory.search only                  note vs today's results: CURRENT, STALE or NOT_FOUND
```

The closure rule itself is an OpenMinion skill, [skills/closure-policy/SKILL.md](skills/closure-policy/SKILL.md). Fixwatch ingests and admits it through the `openminion skill` commands, and the run record keeps its version hash.

Runs on 18 December 2026 with the current code, OpenAI `gpt-4.1-mini`, SDK 0.1.27. **8 of 9 were accepted**, and the stored note was found again in all 9 recalls:

| issue | accepted | decision | open items (partial / gap / hold) | recall in a new session | LLM calls per accepted run | time per accepted run |
|---|---|---|---|---|---|---|
| #384 | 3 of 3 | KEEP_OPEN | 1 / 5 / 1 | CURRENT in 3 of 3 | 27 to 28 | 82 to 94 s |
| #474 | 3 of 3 | KEEP_OPEN | 3 / 5 / 1 | CURRENT in 3 of 3 | 27 to 28 | 90 to 101 s |
| #478 | 2 of 3 | KEEP_OPEN | 3 / 5 / 1 | CURRENT in 3 of 3 | 27 to 28 | 89 to 92 s |

In the rejected #478 run the auditor returned `BUG on versions 0.1.14 to 0.1.23` where the stored value is `0.1.14 to 0.1.23`. The meaning is right, but the field has to be copied exactly, so the run stopped there and wrote nothing. Every run, the rejected one included, is in `data/triage/runs.jsonl`. One accepted run costs about $0.03 at list price. Nine runs on three issues is a small sample.

**Why use a model here at all?** For the decision alone, you don't need one. All 53 checked issues still have open checklist items, so the right answer is KEEP_OPEN every time, and plain code already knows it. That is why triage is a fair test of the SDK: every step of a multi-agent run can be marked against a known answer. It needed the gate. In one development run the model wrote that #384 can be closed while five checklist items were open. The gate rejected the run, and nothing was written to memory. (That record was overwritten by later runs of #384.) The 27 or 28 model calls are what this workflow costs on 0.1.27, not what the question needs.

It needs an OpenMinion profile with memory on. This is the setup used for the runs above:

```
export OPENMINION_HOME=$PWD/.omhome-triage
uv run openminion setup --provider openai --model gpt-4.1-mini --no-chat
# in agents.json: runtime.memory_enabled true, self_improvement.enabled false
uv run fixwatch triage --issue 384
uv run fixwatch triage --issue 384 --recall
```

Without `--auto-approve`, the memory write and the task each ask you first. A request that fails the fact check is refused before you are asked.

Limits:

- CAN_CLOSE has never been the right answer on real data. Only the unit tests cover that branch.
- The recorded runs used `--auto-approve`, so those approvals are logged as `auto`.
- No triage run has completed on local `qwen3:8b`. The only attempt used an earlier design and was stopped.
- The weekly task is a reminder that fires only while the OpenMinion daemon is running. We tested that it is created, not that it fires a week later. Each triage run adds another one.
- Earlier versions of this workflow failed seven times before this design held. [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md) says what went wrong.

## CI

`.github/workflows/matrix.yml` runs on every push to `main` and on manual dispatch, on Ubuntu with Python 3.12. It installs the project, runs the tests, deletes `results/golden/` so that nothing is resumed from a committed Windows run, runs the full golden matrix with 3 repeats, and uploads `results/` and `REPORT_GOLDEN.md` as the `fixwatch-golden` artifact. A newer push cancels a run that's still in progress. Run [49826767530](https://github.com/Dakshhhhh-ops/fixwatch/actions/runs/49826767530) completed green on commit f026e8a in 50m20s over all 53 checks. The committed `results/golden/` and `REPORT_GOLDEN.md` are taken from its artifact. Its `dev` cells ran on 7a9872b. `.github/workflows/pages.yml` rebuilds the dashboard with `fixwatch site` and deploys it to https://dakshhhhh-ops.github.io/fixwatch/.

## How this differs from related projects

- openminion-veritas ([LBCron/openminion-veritas](https://github.com/LBCron/openminion-veritas)) wrote and merged the fix PRs for #821, #823, #824, #825 and #826. Fixwatch independently confirms that those fixes shipped, and in which wheel. It doesn't verify patches of its own.
- Gauntlet ([codeswithroh/openminion-gauntlet](https://github.com/codeswithroh/openminion-gauntlet), [community-projects #223](https://github.com/cortensor/community-projects/pull/223)) also probes the 10 building blocks, on one SDK release and several real models, the Cortensor Portal among them. Fixwatch's probes use a scripted provider and vary the release instead: each runs on every wheel from 0.1.10 to `dev`. Gauntlet tells you which blocks work on your model; Fixwatch tells you which release broke or fixed one.
- FirstBad ([Investorquab/firstbad](https://github.com/Investorquab/firstbad), [community-projects #226](https://github.com/cortensor/community-projects/pull/226)) is the closest project. It searches any PyPI package's releases for the one that broke or fixed something, also with three verdicts, and an agent can write its test. It answers one bug at a time and runs only the releases its search needs, which is faster. Fixwatch also works on any PyPI package. It runs every release in range, so it sees a fix that regressed and came back, and it refuses a check that reads the version number instead of the behaviour. For OpenMinion it covers the whole awaiting-release backlog and maps each check to what the issue thread still asks for.
- ReproMinion ([gopanihitansh5-collab/reprominion](https://github.com/gopanihitansh5-collab/reprominion), [community-projects #238](https://github.com/cortensor/community-projects/pull/238)) turns an issue into a script that fails on one pinned version. `fixwatch extract` starts the same way, but a script that fails is not enough for it: the script must also pass on a fixed wheel, and still fail when the old wheel carries the new version number.
- minion-qa ([driftwork-dev/minion-qa](https://github.com/driftwork-dev/minion-qa), [community-projects #200](https://github.com/cortensor/community-projects/pull/200)) audits a repo for release readiness. Fixwatch starts from OpenMinion's own bug backlog.
- pinbump ([community-projects #150](https://github.com/cortensor/community-projects/pull/150)) reads the changelog to suggest a version bump. Fixwatch runs code on each wheel instead.
- repro-check ([community-projects #130](https://github.com/cortensor/community-projects/pull/130)) checks a bug-report draft before it is filed. Fixwatch works after the fix is merged.
- minionprobe ([community-projects #138](https://github.com/cortensor/community-projects/pull/138)) re-runs its author's own fixes on two releases, with the old release as a control. Fixwatch uses the same old-versus-new control, but runs it across every wheel in between, on other people's issues.

## Limitations

- The committed results come from Linux CI. Fixwatch was built on Windows 11, and a check that touches paths, processes or text encodings can behave differently there. An earlier Windows run gave #805 no BUG cell because its check decoded child output with the Windows code page. Checks now decode subprocess output as UTF-8.
- A check encodes one reading of the accepted fix. Some cover only part of an issue (see `checks/GOLDEN_NOTES.md`). A FIXED verdict means the behaviour this check looks for is fixed, not that every symptom in the thread is gone. Acceptance can need more than one check. #790's acceptance list, for example, includes neighbour controls that the check does not run. [CHECKLIST_MAP.md](CHECKLIST_MAP.md) lists what each check leaves out.
- The reported version comes from the issue date.
- Golden checks that use private APIs can stop running on a later release (they give "could not run", not a verdict).
- The extractor was run on 5 of the 68 issues with `gpt-4.1-mini` (3 proved) and on 6 with local `qwen3:8b` (0 proved). The accept rule tests a script on the reported version and one newer version, so a check can still be wrong on a version in between; the matrix and `agree` catch that. All 53 golden matrix checks are hand-written.
- On the Cortensor Portal only `fixwatch ask` has finished (4 of 6 recorded runs accepted after the fixes). The extractor, triage and digest results come from OpenAI `gpt-4.1-mini` or local `qwen3:8b`, as marked. The Portal cuts long prompts, and the extractor's are long.
- Issues that need a live provider, a secret or an outside service are listed with a typed reason, not checked.
- Checks run untrusted code without a sandbox (see above).
- The building-block probes use a scripted offline provider, so a PASS says the SDK path works, not that a real model uses it well.
- `checks_closed/` cells are single runs, not the matrix's 3.

## Docs

[ACCEPTANCE.md](ACCEPTANCE.md) · [CHECKLIST_MAP.md](CHECKLIST_MAP.md) · [REPORT_GOLDEN.md](REPORT_GOLDEN.md) · [STATUS.md](STATUS.md) · [RELEASE.md](RELEASE.md) · [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md) · [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md) · [STILL_REPRODUCES.md](STILL_REPRODUCES.md) (checks that first disagreed with the label) · [checks/GOLDEN_NOTES.md](checks/GOLDEN_NOTES.md) · [checks_closed/FINDINGS.md](checks_closed/FINDINGS.md) · [BUG_REPORTS.md](BUG_REPORTS.md)

## Data

- `data/issues.json`: open awaiting-release issues, no bodies.
- `data/issues_full.json`: the same with bodies, gitignored.
- `data/fixes.json`: merged fix PRs and the last maintainer comment per issue.
- `data/golden_skips.json`: typed skips.
- `data/refusals.json`, `data/extract_log.json`: extractor outcome and usage per issue (written by `extract`).
- `data/traces/<issue>.jsonl`: the extractor's streamed SDK events per issue, trimmed to 200 characters per field (written by `extract`). #446 has none: its run called no tool and streamed nothing.
- `data/triage/runs.jsonl`: every `triage` and `--recall` run since 18 December 2026, 16:14 UTC, rejected ones included. Earlier development runs were not kept.
- `data/triage/<issue>.json`, `data/triage/<issue>.recall.json`: the last run per issue, with the audit, decision, approvals, completed tools and token use.
- `data/pins.json`: the dependency cutoff date and the `dev` commit.
- `releases.json`: PyPI upload time per version (sets the reported version).
- `data/wheels.json`: filename, SHA256 and upload time of each release's `py3-none-any` wheel, from the PyPI JSON API (written by `fixwatch wheels`).
- `data/thread_evidence.json`: what each issue thread already says, gathered by hand (see below).
- `data/accepted_fixes.json`: the accepted fix PR(s) per checked issue (used by `ACCEPTANCE.md`).
- `data/diagnostics.json`: `openminion doctor` per cached venv (written by `fixwatch doctor`).
- `data/summarize_log.json`, `drafts/maintainer_digest.md`: the last `fixwatch summarize` run and its accepted draft.

`data/thread_evidence.json` has no command that rebuilds it. On 2026-12-16 we read each of the 53 threads with `gh issue view --comments` and recorded four things per issue: the accepted fix PR, any published-package verification of that fix (the versions it names, whether the reporter, a maintainer or someone else posted it, and a link to the comment), any reason a maintainer gave for keeping the issue open (with a link), and the date we checked. A comment only counts as a verification if it names a released version and says the accepted fix works there. Where a thread did not say this clearly, we left the field empty instead of guessing. The "held" entries for #752, #803 and #1029 are not open problems: the fix was accepted and the issue is waiting for the maintainer's closure pass.

## License

MIT, see [LICENSE](LICENSE).
